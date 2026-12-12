// Explicit retained-source reads from a caller-pinned restored forward bundle.
// This is not an extractor, a new source capture, or a complete history restore.
import { createHash } from 'node:crypto';
import { constants } from 'node:fs';
import { lstat, open } from 'node:fs/promises';
import { dirname, join, posix, resolve } from 'node:path';
import { isDeepStrictEqual } from 'node:util';

export const MAX_MANIFEST_BYTES = 4_000_000;
export const MAX_METADATA_BYTES = 1_000_000;
export const MAX_SOURCE_BYTES = 3_000_000;
const MAX_ENTRIES = 5000;
const CONSTRUCT = Symbol('pinned restored source');
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const NAR_VENUES = { 3: 'OBIHIRO', 4: 'ASAHIKAWA', 5: 'MONBETSU', 6: 'SAPPORO',
  10: 'MORIOKA', 11: 'MIZUSAWA', 18: 'URAWA', 19: 'FUNABASHI', 20: 'OI',
  21: 'KAWASAKI', 22: 'KANAZAWA', 23: 'KASAMATSU', 24: 'NAGOYA',
  27: 'SONODA', 28: 'HIMEJI', 31: 'KOCHI', 32: 'SAGA' };
const JRA_VENUES = ['SAPPORO', 'HAKODATE', 'FUKUSHIMA', 'NIIGATA', 'TOKYO',
  'NAKAYAMA', 'CHUKYO', 'KYOTO', 'HANSHIN', 'KOKURA'];

function pathString(value, absolute) {
  if (typeof value !== 'string' || !value || value.includes('\\') || value.includes('\0') ||
      posix.isAbsolute(value) !== absolute || value.split('/').includes('..') ||
      posix.normalize(value) !== value || value === '.' || value.startsWith('//')) {
    throw new Error('invalid restored source manifest path');
  }
  return value;
}
function digest(value) {
  if (typeof value !== 'string' || !/^[a-f0-9]{64}$/.test(value)) {
    throw new Error('restored source requires an exact SHA256');
  }
  return value;
}
async function regularPath(path, directory = false) {
  const absolute = resolve(path);
  for (let part = absolute; ; part = dirname(part)) {
    const info = await lstat(part);
    if (info.isSymbolicLink()) throw new Error('restored source symlinks are forbidden');
    if (part === absolute && !(directory ? info.isDirectory() : info.isFile())) {
      throw new Error('restored source file is missing or not regular');
    }
    if (part === dirname(part)) break;
  }
  return absolute;
}
async function boundedRead(path, limit) {
  if (!Number.isSafeInteger(limit) || limit < 0) throw new Error('invalid restored source read limit');
  const absolute = await regularPath(path);
  const file = await open(absolute, constants.O_RDONLY | constants.O_NOFOLLOW);
  try {
    const info = await file.stat();
    if (!info.isFile()) throw new Error('restored source file is not regular');
    if (info.size > limit) throw new Error('restored source exceeds byte limit');
    const data = Buffer.alloc(limit + 1);
    let count = 0;
    while (count < data.length) {
      const { bytesRead } = await file.read(data, count, data.length - count, count);
      if (!bytesRead) break;
      count += bytesRead;
    }
    if (count > limit) throw new Error('restored source exceeds byte limit');
    return data.subarray(0, count);
  } finally { await file.close(); }
}
function decode(bytes, encoding = 'utf-8') {
  const aliases = { cp932: 'shift_jis', shift_jis: 'shift_jis', 'utf-8-sig': 'utf-8', 'utf-8': 'utf-8' };
  if (!Object.hasOwn(aliases, encoding)) throw new Error('unsupported official source encoding');
  return new TextDecoder(aliases[encoding], { fatal: true }).decode(bytes);
}

export class RestoredSourceResolver {
  #root;
  #mapping;
  #manifestSha256;
  constructor(token, root, mapping, manifestSha256) {
    if (token !== CONSTRUCT) throw new Error('use RestoredSourceResolver.create with a pinned manifest');
    this.#root = root; this.#mapping = mapping; this.#manifestSha256 = manifestSha256;
  }
  static async create({ manifestPath, restoredRoot, expectedManifestSha256 }) {
    const expected = digest(expectedManifestSha256);
    const root = await regularPath(restoredRoot, true);
    const bytes = await boundedRead(manifestPath, MAX_MANIFEST_BYTES);
    if (sha(bytes) !== expected) throw new Error('restored source manifest SHA mismatch');
    const manifest = JSON.parse(decode(bytes));
    if (manifest?.schema !== 'prism.forward_evidence_bundle/v2' || !Array.isArray(manifest.entries) ||
        !manifest.entries.length || manifest.entries.length > MAX_ENTRIES) {
      throw new Error('invalid restored source manifest schema or entries');
    }
    const mapping = new Map(), paths = new Set();
    for (const row of manifest.entries) {
      const original = pathString(row?.original_path, true), relative = pathString(row?.archive_path, false);
      const hash = digest(row?.sha256), size = row?.bytes;
      if (!Number.isSafeInteger(size) || size < 0) throw new Error('invalid restored source manifest byte count');
      if (mapping.has(original) || paths.has(relative)) throw new Error('duplicate restored source manifest mapping');
      mapping.set(original, { relative, hash, size }); paths.add(relative);
    }
    return new RestoredSourceResolver(CONSTRUCT, root, mapping, expected);
  }
  get manifestSha256() { return this.#manifestSha256; }
  async read(originalPath, { maxBytes }) {
    if (!Number.isSafeInteger(maxBytes) || maxBytes < 0) throw new Error('invalid restored source read limit');
    const original = pathString(originalPath, true), row = this.#mapping.get(original);
    if (!row) throw new Error('original source path absent from pinned restore manifest');
    if (row.size > maxBytes) throw new Error('restored source exceeds byte limit');
    const bytes = await boundedRead(join(this.#root, row.relative), maxBytes);
    if (bytes.length !== row.size || sha(bytes) !== row.hash) {
      throw new Error('restored source bytes do not match manifest SHA or size');
    }
    return bytes;
  }
}

function officialUrl(value, authority) {
  const url = new URL(value);
  const originalPath = typeof value === 'string' ? /^https:\/\/[^/?#]+([^?#]*)/.exec(value)?.[1] : null;
  const expectedPath = authority === 'NAR' ? '/KeibaWeb/TodayRaceInfo/DebaTable' : '/JRADB/accessD.html';
  if (url.protocol !== 'https:' || url.username || url.password || url.port || url.hash ||
      originalPath !== expectedPath ||
      !(authority === 'NAR' ? url.hostname === 'www.keiba.go.jp' && url.pathname === '/KeibaWeb/TodayRaceInfo/DebaTable'
        : ['www.jra.go.jp', 'jra.go.jp'].includes(url.hostname) && url.pathname === '/JRADB/accessD.html')) {
    throw new Error('official numbered racecard URL required');
  }
  return url;
}
function dateDigits(year, month, day) {
  const date = new Date(Date.UTC(Number(year), Number(month) - 1, Number(day)));
  if (date.getUTCFullYear() !== Number(year) || date.getUTCMonth() + 1 !== Number(month) || date.getUTCDate() !== Number(day)) {
    throw new Error('invalid official race date');
  }
  return `${year}${String(month).padStart(2, '0')}${String(day).padStart(2, '0')}`;
}
function identity(value, authority) {
  const url = officialUrl(value, authority);
  if (authority === 'NAR') {
    const keys = ['k_raceDate', 'k_babaCode', 'k_raceNo'];
    if (keys.some(key => url.searchParams.getAll(key).length !== 1)) throw new Error('NAR race identity is missing');
    const day = /^(\d{4})\/(\d{1,2})\/(\d{1,2})$/.exec(url.searchParams.get(keys[0]));
    const code = url.searchParams.get(keys[1]), number = url.searchParams.get(keys[2]);
    if (!day || !/^\d+$/.test(code) || !/^\d+$/.test(number) ||
        !Object.hasOwn(NAR_VENUES, Number(code)) || Number(number) < 1 || Number(number) > 12) {
      throw new Error('invalid NAR race identity');
    }
    return `${dateDigits(...day.slice(1))}-NAR-${NAR_VENUES[Number(code)]}-${String(Number(number)).padStart(2, '0')}`;
  }
  if (url.searchParams.getAll('CNAME').length !== 1) throw new Error('JRA race identity is missing');
  const match = /^pw01dde(?:01|10)(\d{2})(\d{4})(\d{2})(\d{2})(\d{2})(\d{8})\/[A-F0-9]{2}$/.exec(url.searchParams.get('CNAME'));
  if (!match || !JRA_VENUES[Number(match[1]) - 1] || match[2] !== match[6].slice(0, 4) || Number(match[5]) < 1 || Number(match[5]) > 12) {
    throw new Error('invalid JRA race identity');
  }
  const day = match[6]; dateDigits(day.slice(0, 4), day.slice(4, 6), day.slice(6, 8));
  return `${day}-JRA-${JRA_VENUES[Number(match[1]) - 1]}-${match[5]}`;
}
function timestamp(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(value) ||
      !Number.isFinite(Date.parse(value))) throw new Error('invalid official capture timestamp');
  dateDigits(value.slice(0, 4), value.slice(5, 7), value.slice(8, 10));
  if (Number(value.slice(11, 13)) > 23 || Number(value.slice(14, 16)) > 59 || Number(value.slice(17, 19)) > 59) {
    throw new Error('invalid official capture timestamp');
  }
  return Date.parse(value);
}

export async function verifyRestoredRacecardSource(card, { sourceResolver } = {}) {
  if (!(sourceResolver instanceof RestoredSourceResolver)) throw new Error('explicit pinned RestoredSourceResolver required');
  if (!['JRA', 'NAR'].includes(card?.authority) || card.source_verified !== true) throw new Error('verified official racecard required');
  const raw = await sourceResolver.read(card.raw_source_path, { maxBytes: MAX_SOURCE_BYTES });
  const metadata = JSON.parse(decode(await sourceResolver.read(card.raw_source_metadata_path, { maxBytes: MAX_METADATA_BYTES })));
  if (!raw.length || sha(raw) !== card.source_sha256) throw new Error('official source bytes do not match saved SHA or byte limit');
  const race = identity(card.official_url, card.authority), nar = card.authority === 'NAR';
  if (metadata?.schema !== (nar ? 'prism.official_source_snapshot/v1' : 'prism.official_racecard_source/v1') ||
      race !== card.race_id || metadata.race_id !== race || identity(metadata.requested_url, card.authority) !== race ||
      metadata.official_url !== card.official_url || identity(metadata.official_url, card.authority) !== race ||
      metadata[nar ? 'source_sha256' : 'sha256'] !== card.source_sha256 || metadata.captured_at !== card.captured_at ||
      metadata[nar ? 'body_path' : 'raw_path'] !== card.raw_source_path || metadata.timestamp_basis !== 'observed_at_collection' ||
      (nar && (!isDeepStrictEqual(metadata, card.source_evidence) || metadata.authority !== 'NAR' ||
        metadata.encoding !== 'utf-8-sig' || metadata.mode !== 'LIVE_FETCH' || metadata.response_identity_verified !== true))) {
    throw new Error('official capture metadata mismatch');
  }
  const observed = timestamp(metadata.captured_at), off = timestamp(card.off_at);
  if (observed > Date.now() || observed >= off) throw new Error('official source was not captured before off');
  decode(raw, metadata.encoding);
  return true;
}
