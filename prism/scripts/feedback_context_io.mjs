// Storage decoding only: the parsed context and its canonical input hash do not change.
import { createReadStream } from 'node:fs';
import { lstat } from 'node:fs/promises';
import { basename, dirname, isAbsolute, join } from 'node:path';
import { createHash } from 'node:crypto';
import { gunzipSync } from 'node:zlib';

export const MAX_FEEDBACK_BYTES = 64 * 1024 * 1024;
const REFERENCE_SCHEMA = 'prism.feedback_context_reference/v1';
const PARTS_SCHEMA = 'prism.feedback_context_parts/v1';
const BINDINGS = ['as_of', 'current_race_id', 'racecard_source_sha256', 'source_database_sha256'];
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const exactKeys = (value, keys) => object(value) && Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));
const validBindings = value => exactKeys(value, BINDINGS) && Object.values(value).every(item => typeof item === 'string') &&
  /^[\x00-\x7f]{1,64}$/.test(value.as_of) && /^[\x00-\x7f]{1,256}$/.test(value.current_race_id) &&
  ['racecard_source_sha256', 'source_database_sha256'].every(key => /^[a-f0-9]{64}$/.test(value[key]));

async function noSymlinks(path) {
  // Keep .. components while checking: resolving first can hide a symlink.
  const absolute = isAbsolute(path) ? path : `${process.cwd()}/${path}`;
  let current = '';
  for (const part of absolute.split('/').filter(Boolean)) {
    current += `/${part}`;
    try {
      if ((await lstat(current)).isSymbolicLink()) throw new Error('feedback context path symlink is forbidden');
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
  }
}

async function contextBytes(path, maxExpandedBytes, resolveReference = true) {
  await noSymlinks(path);
  const compressed = path.endsWith('.json.gz');
  if (!compressed && !path.endsWith('.json')) throw new Error('feedback context requires .json or .json.gz');
  const chunks = [];
  let length = 0;
  for await (const chunk of createReadStream(path)) {
    length += chunk.length;
    if (length > maxExpandedBytes) throw new Error('feedback context exceeds byte limit');
    chunks.push(chunk);
  }
  const encoded = Buffer.concat(chunks);
  if ((encoded[0] === 0x1f && encoded[1] === 0x8b) !== compressed) {
    throw new Error('feedback context extension/magic mismatch');
  }
  let data;
  try {
    data = compressed ? gunzipSync(encoded, { maxOutputLength: maxExpandedBytes }) : encoded;
  } catch (error) {
    throw new Error('invalid or oversized gzip feedback context', { cause: error });
  }
  const value = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(data));
  if (resolveReference && value?.schema === REFERENCE_SCHEMA) return sharedContextBytes(path, value, maxExpandedBytes);
  return data;
}

async function sharedContextBytes(path, value, maxExpandedBytes) {
  const { common, bindings, key_order: order } = value;
  if (!exactKeys(value, ['schema', 'common', 'bindings', 'key_order', 'expanded_bytes', 'expanded_sha256']) ||
      !exactKeys(common, ['file', 'sha256', 'bytes']) || !/^[a-f0-9]{64}$/.test(common.sha256 ?? '') ||
      common.file !== `${common.sha256}.json.gz` || !Number.isSafeInteger(common.bytes) || common.bytes < 1 || common.bytes > maxExpandedBytes ||
      !validBindings(bindings) || !Array.isArray(order) || order.some(key => typeof key !== 'string') ||
      new Set(order).size !== order.length || !Number.isSafeInteger(value.expanded_bytes) ||
      value.expanded_bytes < 1 || value.expanded_bytes > maxExpandedBytes || !/^[a-f0-9]{64}$/.test(value.expanded_sha256 ?? '')) {
    throw new Error('invalid shared feedback reference identity or byte limit');
  }
  const pool = join(dirname(dirname(path)), '.feedback-context-pool');
  const blobPath = join(pool, common.file);
  let data;
  try {
    data = await contextBytes(blobPath, maxExpandedBytes, false);
  } catch (error) {
    throw new Error('shared feedback blob unavailable or invalid', { cause: error });
  }
  if (data.length !== common.bytes || sha(data) !== common.sha256) throw new Error('shared feedback blob hash or size mismatch');
  const blob = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(data));
  if (!exactKeys(blob, ['schema', 'parts']) || blob.schema !== PARTS_SCHEMA || !object(blob.parts)) {
    throw new Error('invalid shared feedback blob schema');
  }
  const commonKeys = Object.keys(blob.parts), allKeys = [...commonKeys, ...BINDINGS];
  if (commonKeys.some(key => BINDINGS.includes(key)) || allKeys.length !== order.length ||
      !allKeys.every(key => order.includes(key)) || Object.values(blob.parts).some(part => typeof part !== 'string')) {
    throw new Error('invalid shared feedback parts or bindings');
  }
  for (const part of Object.values(blob.parts)) JSON.parse(part);
  const merged = { ...blob.parts, ...Object.fromEntries(Object.entries(bindings).map(([key, item]) => [key, JSON.stringify(item)])) };
  const fields = order.map(key => `${JSON.stringify(key)}: ${merged[key]}`);
  const size = 3 + Math.max(0, fields.length - 1) * 2 + fields.reduce((total, field) => total + Buffer.byteLength(field), 0);
  if (size > maxExpandedBytes || size !== value.expanded_bytes) throw new Error('shared feedback expanded hash or byte limit mismatch');
  const restored = Buffer.from(`{${fields.join(', ')}}\n`);
  if (restored.length > maxExpandedBytes || restored.length !== value.expanded_bytes || sha(restored) !== value.expanded_sha256) {
    throw new Error('shared feedback expanded hash or byte limit mismatch');
  }
  JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(restored));
  return restored;
}

async function optionalBytes(path, maxExpandedBytes) {
  try { return await contextBytes(path, maxExpandedBytes); }
  catch (error) { if (error.code === 'ENOENT') return null; throw error; }
}

export async function readFeedbackContextBytes(path, { maxExpandedBytes = MAX_FEEDBACK_BYTES } = {}) {
  if (!Number.isSafeInteger(maxExpandedBytes) || maxExpandedBytes < 1 || maxExpandedBytes > MAX_FEEDBACK_BYTES) throw new Error('invalid feedback byte limit');
  if (!path.endsWith('.json') && !path.endsWith('.json.gz')) {
    throw new Error('feedback context requires .json or .json.gz');
  }
  const raw = path.endsWith('.json.gz') ? path.slice(0, -3) : path;
  const [rawBytes, gzipBytes] = await Promise.all([
    optionalBytes(raw, maxExpandedBytes), optionalBytes(`${raw}.gz`, maxExpandedBytes),
  ]);
  if (rawBytes && gzipBytes && !rawBytes.equals(gzipBytes)) throw new Error('raw/gzip feedback context bytes disagree');
  const bytes = rawBytes ?? gzipBytes;
  if (!bytes) throw new Error(`feedback context missing: ${path}`);
  return bytes;
}

export async function readFeedbackContext(path, { card, ...options } = {}) {
  const bytes = await readFeedbackContextBytes(path, options);
  const value = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes));
  if (card) {
    const stage = card.entry_stage;
    if (![undefined, 'DRAW_CONFIRMED', 'DECLARATIONS'].includes(stage)) throw new Error('unsupported feedback racecard entry_stage');
    const named = /^feedback-context-(numbered|declarations)-v\d+-([a-f0-9]{64})(?:-[a-f0-9]{16})?\.json$/.exec(basename(path.endsWith('.gz') ? path.slice(0, -3) : path));
    if (named && (named[1] !== (stage === 'DECLARATIONS' ? 'declarations' : 'numbered') || named[2] !== card.source_sha256)) {
      throw new Error('feedback context filename entry_stage or source identity mismatch');
    }
    if (value.current_race_id !== card.race_id || value.racecard_source_sha256 !== card.source_sha256 ||
        !/^[a-f0-9]{64}$/.test(value.source_database_sha256 ?? '')) {
      throw new Error('feedback context race or source identity mismatch');
    }
  }
  return value;
}
