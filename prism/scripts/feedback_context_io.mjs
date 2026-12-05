// Storage decoding only: the parsed context and its canonical input hash do not change.
import { createReadStream } from 'node:fs';
import { basename } from 'node:path';
import { gunzipSync } from 'node:zlib';

export const MAX_FEEDBACK_BYTES = 64 * 1024 * 1024;

async function contextBytes(path, maxExpandedBytes) {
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
  JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(data));
  return data;
}

async function optionalBytes(path, maxExpandedBytes) {
  try { return await contextBytes(path, maxExpandedBytes); }
  catch (error) { if (error.code === 'ENOENT') return null; throw error; }
}

export async function readFeedbackContext(path, { maxExpandedBytes = MAX_FEEDBACK_BYTES, card } = {}) {
  if (!Number.isSafeInteger(maxExpandedBytes) || maxExpandedBytes < 1) throw new Error('invalid feedback byte limit');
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
  const value = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes));
  if (card) {
    const stage = card.entry_stage;
    if (![undefined, 'DRAW_CONFIRMED', 'DECLARATIONS'].includes(stage)) throw new Error('unsupported feedback racecard entry_stage');
    const named = /^feedback-context-(numbered|declarations)-v\d+-([a-f0-9]{64})\.json$/.exec(basename(raw));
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
