/** Preserve actual partial observations without inventing specialist scores. */
export function validateVideoObservationInputs(records, card, asOf) {
  if (!Array.isArray(records)) throw new Error('video observations must be an array');
  const horses = new Map(card.active_runners.map(horse => [horse.horse_no, horse.horse_name]));
  const ids = new Set();
  const cutoff = Date.parse(asOf), off = Date.parse(card.off_at);
  for (const record of records) {
    const url = new URL(record.source_url);
    const checked = Date.parse(record.checked_at);
    if (record.schema !== 'prism.local_video_evidence/v1' || record.race_id !== card.race_id ||
        horses.get(record.horse_no) !== record.horse_name || !record.evidence_id || ids.has(record.evidence_id) ||
        record.status !== 'PARTIAL_REVIEW' || record.method !== 'BROWSER_VISUAL_SAMPLES' ||
        record.material_kind !== 'REAL' || record.whole_video_review_verified !== false ||
        url.protocol !== 'https:' || url.hostname !== 'jra.webcdn.stream.ne.jp' ||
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
    ids.add(record.evidence_id);
  }
  return records;
}
