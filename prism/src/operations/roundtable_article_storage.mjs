/** Exact-byte storage protocol for validated Markdown; no source generation. */
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { lstat, readFile, realpath, stat } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const bridge = fileURLToPath(new URL('../../scripts/write_roundtable_article.py', import.meta.url));
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const fields = ['payload_bytes', 'free_bytes', 'reserve_bytes', 'required_free_bytes',
  'block_rounded_estimate_bytes', 'estimated_block_bytes', 'metadata_allowance_bytes'];
const sameKeys = (value, keys) => object(value) && Object.keys(value).sort().join(',') === [...keys].sort().join(',');

/** Reject retained destinations before loading originals, Python or config. */
export async function validateArticleOutput(output) {
  if (typeof output !== 'string' || !output) throw new Error('Markdown output path must be nonempty');
  const path = resolve(output);
  try {
    await lstat(path);
    throw new Error('EEXIST: immutable Markdown output already exists: ' + path);
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
  }
  if (!(await stat(dirname(path))).isDirectory()) throw new Error('ENOTDIR: Markdown output parent must be a directory');
  return path;
}

/** Return null for verified save, or the original exact-number deferral JSON. */
export async function writeRoundtableArticle(output, data, raceId, config) {
  if (!Buffer.isBuffer(data)) throw new Error('exact UTF-8 article Buffer required');
  if (typeof raceId !== 'string' || !/^\d{8}-(?:JRA|NAR)-[A-Z]+-\d{2}$/.test(raceId)) {
    throw new Error('valid article race identity required');
  }
  const path = await validateArticleOutput(output);
  const args = [bridge, '--out', path, '--race', raceId];
  if (config !== undefined) args.push('--config', config);
  const child = spawnSync(process.env.PYTHON || 'python3', args, {
    input: data, encoding: 'utf8', maxBuffer: 262144, timeout: 30000,
    env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1' },
  });
  if (child.error) throw new Error('roundtable article writer failed: ' + child.error.message);
  if (child.signal) throw new Error('roundtable article writer interrupted: ' + child.signal);
  if (child.status !== 0 && child.status !== 1) throw new Error(child.stderr.trim() || 'roundtable article writer failed');
  let receipt;
  try { receipt = JSON.parse(child.stdout); }
  catch { throw new Error('invalid roundtable article writer receipt'); }
  const identityKeys = ['schema', 'race_id', 'output_path', 'payload_bytes', 'payload_sha256',
    'status', 'text_saved', 'budget_decimal_bytes'];
  const expectedKeys = child.status === 0 ? [...identityKeys, 'paper_storage_admission']
    : [...identityKeys, 'dependent_work_started', 'paper_deferred'];
  if (child.stderr || !sameKeys(receipt, expectedKeys) || receipt.schema !== 'prism.roundtable_article_write/v1' ||
      receipt.race_id !== raceId || receipt.output_path !== path || receipt.payload_bytes !== data.length ||
      receipt.payload_sha256 !== createHash('sha256').update(data).digest('hex')) {
    throw new Error('roundtable article writer receipt identity mismatch');
  }
  if (child.status === 1 && (!Array.isArray(receipt.paper_deferred) || receipt.paper_deferred.length !== 1)) {
    throw new Error('invalid roundtable article writer deferral array');
  }
  const decision = child.status === 0 ? receipt.paper_storage_admission : receipt.paper_deferred[0];
  const budget = receipt.budget_decimal_bytes, exact = {};
  if (!sameKeys(budget, fields)) throw new Error('invalid roundtable article writer budget');
  for (const name of fields) {
    if (typeof budget[name] !== 'string' || !/^(0|[1-9]\d*)$/.test(budget[name]) ||
        !object(decision) || decision[name] !== Number(budget[name])) {
      throw new Error('invalid roundtable article writer storage decision');
    }
    exact[name] = BigInt(budget[name]);
  }
  if (!object(decision) || decision.schema !== 'prism.paper_storage_admission/v1' ||
      decision.stage !== 'roundtable_markdown_write' || decision.payload_bytes !== data.length ||
      decision.output_path !== path || decision.estimate_only !== true || decision.space_reserved !== false ||
      decision.success_guaranteed !== false || decision.bytes_unit !== 'decimal_bytes' || decision.json_saved !== undefined ||
      typeof decision.observed_at !== 'string' || !/(?:Z|[+-]\d{2}:\d{2})$/.test(decision.observed_at) ||
      !Number.isFinite(Date.parse(decision.observed_at)) || decision.probe_directory !== await realpath(dirname(path)) ||
      exact.payload_bytes !== BigInt(data.length) || exact.estimated_block_bytes !== 4096n ||
      exact.metadata_allowance_bytes !== 8192n ||
      exact.block_rounded_estimate_bytes !== (BigInt(data.length) + 4095n) / 4096n * 4096n ||
      exact.required_free_bytes !== exact.reserve_bytes + exact.block_rounded_estimate_bytes + 8192n) {
    throw new Error('invalid roundtable article writer storage decision');
  }
  if (child.status === 1) {
    if (receipt.status !== 'INCOMPLETE' || receipt.text_saved !== false || receipt.dependent_work_started !== false ||
        decision.status !== 'DEFERRED_INSUFFICIENT_STORAGE' || decision.admitted !== false || decision.text_saved !== undefined ||
        (decision.storage_exhausted !== true && exact.free_bytes >= exact.required_free_bytes) ||
        (decision.storage_exhausted === true && (decision.errno !== 28 ||
          decision.failure_basis !== 'ENOSPC_DURING_PAPER_WRITE' || decision.partial_work_may_exist !== true ||
          decision.partial_files_retained !== true || decision.dependent_work_allowed !== false ||
          typeof decision.target_committed !== 'boolean' || decision.mutable_target_replace !== false ||
          !Array.isArray(decision.completed_new_files) ||
          JSON.stringify(decision.completed_new_files) !== JSON.stringify(decision.target_committed ? [path] : []) ||
          typeof decision.temporary_path !== 'string' || !decision.temporary_path.startsWith(path + '.') ||
          !/^[a-f0-9]{32}\.tmp$/.test(decision.temporary_path.slice(path.length + 1))))) {
      throw new Error('invalid roundtable article writer deferral');
    }
    // Keep Python's exact integer tokens rather than reserializing huge values.
    return child.stdout;
  }
  if (receipt.status !== 'SAVED' || receipt.text_saved !== true ||
      decision.status !== 'ADMITTED' || decision.admitted !== true || decision.text_saved !== true ||
      decision.mutable_target_replace !== false || decision.storage_exhausted !== undefined ||
      exact.free_bytes < exact.required_free_bytes) {
    throw new Error('invalid roundtable article writer success');
  }
  if (!(await lstat(path)).isFile() || !(await readFile(path)).equals(data)) {
    throw new Error('roundtable article writer output bytes mismatch');
  }
  return null;
}
