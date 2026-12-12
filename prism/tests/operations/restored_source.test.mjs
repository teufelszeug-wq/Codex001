import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { access, mkdir, mkdtemp, readFile, rename, rm, symlink, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { RestoredSourceResolver, verifyRestoredRacecardSource, MAX_MANIFEST_BYTES,
  MAX_METADATA_BYTES, MAX_SOURCE_BYTES } from '../../src/operations/restored_source.mjs';
import { runForecastPanel } from '../../src/operations/forecast_panel.mjs';

const sha = value => createHash('sha256').update(value).digest('hex');
const URLS = {
  NAR: 'https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/DebaTable?k_raceDate=2026%2F11%2F14&k_babaCode=32&k_raceNo=4',
  JRA: 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=pw01dde0108202605061120261115%2FAE',
};
async function fixture(t, authority = 'NAR') {
  const root = await mkdtemp(join(tmpdir(), 'prism-restored-source-SYNTHETIC-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  const original = join(root, 'original'), restored = join(root, 'restored');
  await mkdir(original); await mkdir(restored);
  const raw = Buffer.from('SYNTHETIC retained source fixture; no official fetch or race outcome');
  const date = authority === 'NAR' ? '2026-11-14' : '2026-11-15';
  const race = authority === 'NAR' ? '20261114-NAR-SAGA-04' : '20261115-JRA-KYOTO-11';
  const rawPath = join(original, 'raw.html'), metadataPath = join(original, 'capture.json');
  const captured = '2026-11-13T01:00:00+00:00', url = URLS[authority];
  const metadata = { schema: authority === 'NAR' ? 'prism.official_source_snapshot/v1' : 'prism.official_racecard_source/v1',
    race_id: race, requested_url: url, official_url: url, captured_at: captured,
    encoding: authority === 'NAR' ? 'utf-8-sig' : 'cp932', actual_publication_time: null,
    timestamp_basis: 'observed_at_collection',
    ...(authority === 'NAR' ? { authority: 'NAR', source_sha256: sha(raw), body_path: rawPath,
      mode: 'LIVE_FETCH', identity_verified: false, response_identity_verified: true }
      : { raw_path: rawPath, sha256: sha(raw) }) };
  const card = { schema: 'prism.official_racecard/v1', authority, race_id: race, race_date: date,
    venue: authority === 'NAR' ? '佐賀' : '京都', race_no: authority === 'NAR' ? 4 : 11,
    race_name: '架空原文移設接続試験', off_at: date + 'T17:00:00+09:00', captured_at: captured,
    official_url: url, source_verified: true, source_verification: authority + '_RACECARD_IDENTITY_MATCH',
    source_sha256: sha(raw), raw_source_path: rawPath, raw_source_metadata_path: metadataPath,
    ...(authority === 'NAR' ? { source_evidence: metadata } : {}),
    course: { surface: 'DIRT', distance_m: 1400, direction: 'RIGHT' },
    runners: [1, 2].map(horse_no => ({ horse_no, frame_no: horse_no,
      horse_name: '架空移設馬' + horse_no, status: 'DECLARED', history: [] })) };
  await writeFile(rawPath, raw); await writeFile(metadataPath, JSON.stringify(metadata));
  const entries = [];
  for (const [number, source] of [rawPath, metadataPath].entries()) {
    const data = await readFile(source), relative = `mapped/${number}.bin`;
    await mkdir(join(restored, 'mapped'), { recursive: true }); await writeFile(join(restored, relative), data);
    entries.push({ original_path: source, archive_path: relative, bytes: data.length, sha256: sha(data) });
  }
  const manifest = { schema: 'prism.forward_evidence_bundle/v2', entries };
  const manifestPath = join(restored, 'manifest.json');
  async function selected(value = manifest) {
    const data = JSON.stringify(value); await writeFile(manifestPath, data);
    return RestoredSourceResolver.create({ manifestPath, restoredRoot: restored, expectedManifestSha256: sha(data) });
  }
  return { root, original, restored, rawPath, metadataPath, metadata, card, manifest, manifestPath, selected };
}

for (const authority of ['NAR', 'JRA']) {
  test(`${authority} exact restored raw/capture binding works with unavailable originals and unchanged card`, async t => {
    const f = await fixture(t, authority), resolver = await f.selected(), before = JSON.stringify(f.card);
    await rename(f.original, join(f.root, 'retained-originals'));
    assert.equal(await verifyRestoredRacecardSource(f.card, { sourceResolver: resolver }), true);
    assert.equal(JSON.stringify(f.card), before);
    assert.equal(resolver.manifestSha256, sha(await readFile(f.manifestPath)));
    await assert.rejects(resolver.read(f.rawPath + '-unknown', { maxBytes: 100 }), /absent from pinned/);
  });
  test(`${authority} changed restored bytes do not fall back to intact originals`, async t => {
    const f = await fixture(t, authority), resolver = await f.selected();
    const original = await readFile(f.rawPath); const corrupted = Buffer.from(original); corrupted[0] ^= 1;
    await writeFile(join(f.restored, f.manifest.entries[0].archive_path), corrupted);
    await assert.rejects(verifyRestoredRacecardSource(f.card, { sourceResolver: resolver }), /manifest SHA or size/);
    assert.deepEqual(await readFile(f.rawPath), original);
  });
  for (const [field, changed] of [['race_id', 'SYNTHETIC-WRONG'], ['source_sha256', 'f'.repeat(64)],
    ['captured_at', '2026-11-13T02:00:00+00:00']]) {
    test(`${authority} unchanged saved ${field} binding is required`, async t => {
      const f = await fixture(t, authority);
      await assert.rejects(verifyRestoredRacecardSource({ ...f.card, [field]: changed },
        { sourceResolver: await f.selected() }), /metadata mismatch|saved SHA/);
    });
  }
  test(`${authority} capture metadata cannot be repointed at restored paths`, async t => {
    const f = await fixture(t, authority), field = authority === 'NAR' ? 'body_path' : 'raw_path';
    f.metadata[field] = join(f.restored, f.manifest.entries[0].archive_path);
    const data = JSON.stringify(f.metadata); await writeFile(join(f.restored, f.manifest.entries[1].archive_path), data);
    Object.assign(f.manifest.entries[1], { bytes: Buffer.byteLength(data), sha256: sha(data) });
    await assert.rejects(verifyRestoredRacecardSource(f.card, { sourceResolver: await f.selected() }), /metadata mismatch/);
  });
  test(`${authority} requested identity cannot be another venue or nonofficial host`, async t => {
    const f = await fixture(t, authority); f.metadata.requested_url = 'https://example.invalid/SYNTHETIC';
    const data = JSON.stringify(f.metadata); await writeFile(join(f.restored, f.manifest.entries[1].archive_path), data);
    Object.assign(f.manifest.entries[1], { bytes: Buffer.byteLength(data), sha256: sha(data) });
    await assert.rejects(verifyRestoredRacecardSource(f.card, { sourceResolver: await f.selected() }), /official numbered/);
  });
  test(`${authority} capture must be before off and not from the future`, async t => {
    const f = await fixture(t, authority), resolver = await f.selected();
    await assert.rejects(verifyRestoredRacecardSource({ ...f.card, off_at: f.card.captured_at },
      { sourceResolver: resolver }), /before off/);
    f.metadata.captured_at = '2999-11-13T01:00:00+00:00'; f.card.captured_at = f.metadata.captured_at;
    f.card.off_at = '2999-11-15T17:00:00+09:00';
    const data = JSON.stringify(f.metadata); await writeFile(join(f.restored, f.manifest.entries[1].archive_path), data);
    Object.assign(f.manifest.entries[1], { bytes: Buffer.byteLength(data), sha256: sha(data) });
    await assert.rejects(verifyRestoredRacecardSource(f.card, { sourceResolver: await f.selected() }), /before off/);
  });
}

test('manifest must match the separately supplied pinned SHA', async t => {
  const f = await fixture(t); await f.selected();
  await assert.rejects(RestoredSourceResolver.create({ manifestPath: f.manifestPath, restoredRoot: f.restored,
    expectedManifestSha256: '0'.repeat(64) }), /manifest SHA mismatch/);
  await assert.rejects(RestoredSourceResolver.create({ manifestPath: f.manifestPath, restoredRoot: f.restored,
    expectedManifestSha256: undefined }), /exact SHA256/);
});
for (const mutate of [
  m => m.entries.push({ ...m.entries[0], archive_path: 'another.bin' }),
  m => m.entries.push({ ...m.entries[0], original_path: '/SYNTHETIC-another' }),
  m => m.entries[0].archive_path = '../escape',
  m => m.entries[0].archive_path = '/absolute',
  m => m.entries[0].archive_path = 'mapped//0.bin',
  m => m.entries[0].archive_path = 'mapped\\0.bin',
  m => m.entries[0].original_path = 'relative-old',
  m => m.entries[0].bytes = true,
  m => m.entries[0].bytes = -1,
  m => m.entries[0].sha256 = 'untrusted',
  m => m.schema = 'SYNTHETIC-wrong',
]) test('invalid manifest paths, duplicates, schema or byte counts are rejected', async t => {
  const f = await fixture(t), value = structuredClone(f.manifest); mutate(value);
  await assert.rejects(f.selected(value), /manifest|SHA256/);
});
test('symlinked root, manifest, mapped file or mapped ancestor is rejected', async t => {
  const f = await fixture(t); await f.selected();
  const linkRoot = join(f.root, 'linked-root'); await symlink(f.restored, linkRoot);
  await assert.rejects(RestoredSourceResolver.create({ manifestPath: f.manifestPath, restoredRoot: linkRoot,
    expectedManifestSha256: sha(await readFile(f.manifestPath)) }), /symlinks/);
  const manifestLink = join(f.restored, 'manifest-link'); await symlink(f.manifestPath, manifestLink);
  await assert.rejects(RestoredSourceResolver.create({ manifestPath: manifestLink, restoredRoot: f.restored,
    expectedManifestSha256: sha(await readFile(f.manifestPath)) }), /symlinks/);
  const resolver = await f.selected(), mapped = join(f.restored, 'mapped');
  const raw = join(mapped, '0.bin'); await rename(raw, join(mapped, 'kept-raw'));
  await symlink(join(mapped, 'kept-raw'), raw);
  await assert.rejects(resolver.read(f.rawPath, { maxBytes: MAX_SOURCE_BYTES }), /symlinks/);
  await rm(raw); await rename(join(mapped, 'kept-raw'), raw);
  await rename(mapped, join(f.restored, 'kept')); await symlink(join(f.restored, 'kept'), mapped);
  await assert.rejects(resolver.read(f.rawPath, { maxBytes: MAX_SOURCE_BYTES }), /symlinks/);
});
test('declared and actual byte bounds are enforced without unbounded reads', async t => {
  const f = await fixture(t), resolver = await f.selected();
  await assert.rejects(resolver.read(f.rawPath, { maxBytes: 1 }), /byte limit/);
  await assert.rejects(resolver.read(f.rawPath, { maxBytes: true }), /read limit/);
  await writeFile(f.manifestPath, ' '.repeat(MAX_MANIFEST_BYTES + 1));
  await assert.rejects(RestoredSourceResolver.create({ manifestPath: f.manifestPath, restoredRoot: f.restored,
    expectedManifestSha256: sha(await readFile(f.manifestPath)) }), /byte limit/);
  const oversize = structuredClone(f.manifest); oversize.entries[0].bytes = MAX_SOURCE_BYTES + 1;
  await assert.rejects(verifyRestoredRacecardSource(f.card, { sourceResolver: await f.selected(oversize) }), /byte limit/);
  const metadataOversize = structuredClone(f.manifest); metadataOversize.entries[1].bytes = MAX_METADATA_BYTES + 1;
  await assert.rejects(verifyRestoredRacecardSource(f.card, { sourceResolver: await f.selected(metadataOversize) }), /byte limit/);
  const originalRaw = await readFile(f.rawPath);
  await writeFile(join(f.restored, f.manifest.entries[0].archive_path), Buffer.alloc(MAX_SOURCE_BYTES + 1));
  await assert.rejects(verifyRestoredRacecardSource(f.card, { sourceResolver: await f.selected() }), /byte limit/);
  await writeFile(join(f.restored, f.manifest.entries[0].archive_path), originalRaw);
  await writeFile(join(f.restored, f.manifest.entries[1].archive_path), Buffer.alloc(MAX_METADATA_BYTES + 1));
  await assert.rejects(verifyRestoredRacecardSource(f.card, { sourceResolver: await f.selected() }), /byte limit/);
});
test('a lookalike resolver cannot supply unchecked bytes', async t => {
  const f = await fixture(t);
  await assert.rejects(verifyRestoredRacecardSource(f.card, { sourceResolver: { read: async () => Buffer.from('unchecked') } }), /explicit pinned/);
});
test('forecast production hook rejects retained-source mismatch before model call or output creation', async t => {
  const f = await fixture(t), resolver = await f.selected(), output = join(f.root, 'must-not-exist');
  let called = 0;
  await writeFile(join(f.restored, f.manifest.entries[0].archive_path), 'SYNTHETIC corrupt');
  await assert.rejects(runForecastPanel({ rawRacecard: f.card, directory: output, sourceResolver: resolver,
    model: { provider: 'openai', predict: async () => { called++; throw Error('must not call'); } },
    modelIdentity: 'openai:SYNTHETIC' }), /manifest SHA or size/);
  assert.equal(called, 0); await assert.rejects(access(output), { code: 'ENOENT' });
});
test('valid explicit source passes into ordinary panel checks without creating output', async t => {
  const f = await fixture(t), output = join(f.root, 'not-yet-written');
  await rename(f.original, join(f.root, 'kept-originals'));
  await assert.rejects(runForecastPanel({ rawRacecard: f.card, directory: output,
    sourceResolver: await f.selected(), modelIdentity: 'SYNTHETIC-invalid-backend',
    now: () => '2026-11-13T19:00:00+09:00' }), /model and model identity must agree/);
  await assert.rejects(access(output), { code: 'ENOENT' });
});
