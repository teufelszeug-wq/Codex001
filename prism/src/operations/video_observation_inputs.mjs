/** Preserve actual partial observations without inventing specialist scores. */
const HASH = /^[a-f0-9]{64}$/;
function validLocalSamples(record) {
  if (record.method !== 'LOCAL_OPENCV_FRAME_SAMPLING') return true;
  const interval = record.requested_interval;
  if (!HASH.test(record.video_sha256 ?? '') || record.api_requests !== 0 ||
      record.verified_playback_seconds !== 0 || record.semantic_horse_analysis_verified !== false ||
      !Number.isFinite(record.fps) || record.fps <= 0 || !interval ||
      !Number.isFinite(interval.start_seconds) || !Number.isFinite(interval.end_seconds) ||
      interval.start_seconds < 0 || interval.start_seconds >= interval.end_seconds ||
      interval.end_seconds > record.video_duration_seconds) return false;
  if (record.frames.some(frame => !Number.isInteger(frame.frame_index) || frame.frame_index < 0 ||
      !Number.isFinite(frame.approx_seconds) ||
      Math.abs(frame.approx_seconds - frame.frame_index / record.fps) > 1e-6 ||
      frame.approx_seconds < interval.start_seconds || frame.approx_seconds >= interval.end_seconds)) return false;
  // This extractor proves individual samples, never the intervals between them.
  const sampledPoint = row => row.start_seconds === row.end_seconds &&
    record.frames.some(frame => Math.abs(frame.approx_seconds - row.start_seconds) <= 1e-6);
  return record.confirmed_intervals.every(sampledPoint) && record.observations.every(sampledPoint);
}

export function validateVideoObservationInputs(records, card, asOf) {
  if (!Array.isArray(records)) throw new Error('video observations must be an array');
  const horses = new Map(card.active_runners.map(horse => [horse.horse_no, horse.horse_name]));
  const ids = new Set();
  const cutoff = Date.parse(asOf), off = Date.parse(card.off_at);
  for (const record of records) {
    const url = new URL(record.source_url);
    const checked = Date.parse(record.checked_at);
    const methodValid = record.method === 'BROWSER_VISUAL_SAMPLES' ||
      record.method === 'LOCAL_OPENCV_FRAME_SAMPLING';
    const sourceValid = url.hostname === 'jra.webcdn.stream.ne.jp' ||
      (record.method === 'LOCAL_OPENCV_FRAME_SAMPLING' &&
        ['www.jra.go.jp', 'jra.go.jp', 'www.jra.jp', 'jra.jp', 'www.keiba.go.jp', 'keiba.go.jp'].includes(url.hostname));
    if (record.schema !== 'prism.local_video_evidence/v1' || record.race_id !== card.race_id ||
        horses.get(record.horse_no) !== record.horse_name || !record.evidence_id || ids.has(record.evidence_id) ||
        record.status !== 'PARTIAL_REVIEW' || !methodValid ||
        record.material_kind !== 'REAL' || record.whole_video_review_verified !== false ||
        url.protocol !== 'https:' || !sourceValid ||
        url.username || url.password || url.port ||
        !/^\d{4}-\d{2}-\d{2}$/.test(record.source_date ?? '') || record.source_date > card.race_date ||
        !/(?:Z|[+-]\d{2}:\d{2})$/.test(record.checked_at ?? '') ||
        !Number.isFinite(checked) || checked > cutoff || checked >= off ||
        !Array.isArray(record.frames) || !record.frames.length ||
        record.frames.some(frame => !/^[a-f0-9]{64}$/.test(frame.sha256 ?? '')) ||
        !Array.isArray(record.confirmed_intervals) || !record.confirmed_intervals.length ||
        !Array.isArray(record.observations) || !record.observations.length ||
        record.score !== undefined || record.components !== undefined) {
      throw new Error(`unverified or unavailable partial video observation: ${record.evidence_id}`);
    }
    const duration = record.video_duration_seconds;
    const intervalValid = row => Number.isFinite(row.start_seconds) && Number.isFinite(row.end_seconds) &&
      0 <= row.start_seconds && row.start_seconds <= row.end_seconds && row.end_seconds <= duration;
    if (!Number.isFinite(duration) || duration <= 0 || !record.confirmed_intervals.every(intervalValid) ||
        record.observations.some(note => !intervalValid(note) || typeof note.fact !== 'string' || !note.fact.trim() ||
          !record.confirmed_intervals.some(interval => interval.start_seconds <= note.start_seconds && interval.end_seconds >= note.end_seconds))) {
      throw new Error('video observation exceeds the actually confirmed samples');
    }
    if (!validLocalSamples(record)) throw new Error('local video observation lacks verifiable point samples');
    ids.add(record.evidence_id);
  }
  return records;
}
