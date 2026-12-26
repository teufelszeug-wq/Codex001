import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { verifyLocalSpecialistRecord } from './local_program_provenance.mjs';
import * as legacyProbability from './local_win_probabilities_v1_0_0.mjs';

const digest = value => createHash('sha256').update(typeof value === 'string' ? value : JSON.stringify(value)).digest('hex');
export const WIN_PROBABILITY_MODEL_ID = 'prism-local-specialist-softmax';
export const WIN_PROBABILITY_MODEL_VERSION = '1.0.1';
export const WIN_PROBABILITY_IMPLEMENTATION_SHA256 = digest(readFileSync(new URL(import.meta.url), 'utf8'));
export const DEFAULT_WIN_PROBABILITY_TEMPERATURE = 12;
const MAX_EXECUTION_AGE_MS = 60_000;
const time = value => typeof value === 'string' && /(?:Z|[+-]\d{2}:\d{2})$/.test(value) && Number.isFinite(Date.parse(value))
  ? Date.parse(value) : null;
const identities = runners => Array.isArray(runners) ? runners.map(({ horse_no, horse_name }) => ({ horse_no, horse_name }))
  .sort((a, b) => a.horse_no - b.horse_no) : [];
const equal = (left, right) => JSON.stringify(left) === JSON.stringify(right);

function scoreInputs(record) {
  return Array.isArray(record?.diagnoses) ? record.diagnoses.map(({ horse_no, horse_name, score }) =>
    ({ horse_no, horse_name, score })).sort((a, b) => a.horse_no - b.horse_no) : [];
}

function evaluate({ record, card, evidence, asOf, temperature }) {
  if (typeof temperature !== 'number' || !Number.isFinite(temperature) || temperature <= 0) {
    throw new RangeError('softmax temperature must be a finite positive number');
  }
  const run = record?.execution;
  const inputs = scoreInputs(record);
  const runners = identities(card?.active_runners);
  const model = {
    schema: 'prism.local_win_probability/v1', model_id: WIN_PROBABILITY_MODEL_ID,
    model_version: WIN_PROBABILITY_MODEL_VERSION, implementation_sha256: WIN_PROBABILITY_IMPLEMENTATION_SHA256,
    status: 'UNAVAILABLE', reason: null, calibrated: false, trained: false,
    predictive_performance: 'UNVALIDATED', purpose: 'PROSPECTIVE_PROBABILITY_EVALUATION_BASELINE',
    score_assumption: 'HIGHER_SPECIALIST_SCORE_IMPLIES_HIGHER_WIN_PROPENSITY_UNVALIDATED',
    parameters: { temperature, parameter_source: 'FIXED_UNLEARNED_ASSUMPTION' },
    recording_scope: 'NEW_EXECUTION_ONLY', max_execution_age_ms: MAX_EXECUTION_AGE_MS,
    created_at: asOf ?? null, race_id: card?.race_id ?? null, off_at: card?.off_at ?? null,
    entry_stage: card?.entry_stage ?? null,
    source_captured_at: card?.captured_at ?? null, source_card_sha256: card?.source_sha256 ?? null,
    forecaster_id: record?.forecaster_id ?? null, execution_id: record?.execution_id ?? null,
    source_program: {
      provider: run?.provider ?? null, method: run?.method ?? null, program_id: run?.program_id ?? null,
      program_version: run?.program_version ?? null, implementation_sha256: run?.implementation_sha256 ?? null,
      input_sha256: run?.input_sha256 ?? null,
    },
    input_sources: [...(run?.input_sources ?? [])], active_runners: runners,
    input_scores_sha256: digest(inputs),
    description: '専門評価を固定温度で変換した未学習・未校正の評価用ベースライン。実証済みの勝率や学習改善ではない。',
  };
  const unavailable = reason => ({ win_probabilities: null, probability_model: { ...model, reason } });
  if (record?.saved_at !== undefined || record?.content_sha256 !== undefined) return unavailable('SAVED_FORECAST_IMMUTABLE');
  if (record?.win_probabilities !== undefined || record?.probability_model !== undefined) return unavailable('PROBABILITIES_ALREADY_RECORDED');
  if (run?.provider !== 'local_program' || record?.mode !== 'independent_specialist_program') return unavailable('LOCAL_PROGRAM_REQUIRED');
  if (!record?.execution_id || !verifyLocalSpecialistRecord(record, { card, evidence, scoringOnly: true })) {
    return unavailable('PROGRAM_PROVENANCE_MISMATCH');
  }
  if (typeof card?.race_id !== 'string' || !card.race_id.trim() || card.source_verified !== true ||
      !/^[a-f0-9]{64}$/.test(card.source_sha256 ?? '')) return unavailable('VERIFIED_RACE_CONTEXT_REQUIRED');
  const now = time(asOf), off = time(card.off_at), captured = time(card.captured_at);
  const started = time(run.started_at), finished = time(run.finished_at);
  if ([now, off, captured, started, finished].some(value => value === null)) return unavailable('OFFSET_AWARE_EXECUTION_CLOCK_REQUIRED');
  if (now >= off || finished >= off) return unavailable('POST_OFF_PROBABILITIES_FORBIDDEN');
  if (captured > started || started > finished || finished > now) return unavailable('EXECUTION_AVAILABILITY_MISMATCH');
  if (now - finished > MAX_EXECUTION_AGE_MS) return unavailable('EXECUTION_TOO_OLD_FOR_NEW_PROBABILITIES');
  if (card.entry_stage === 'DECLARATIONS') return unavailable('OFFICIAL_NUMBERED_FIELD_REQUIRED');
  if (runners.length < 2) return unavailable('FIELD_TOO_SMALL');
  if (runners.some(row => !Number.isInteger(row.horse_no) || row.horse_no <= 0 || !row.horse_name) ||
      new Set(runners.map(row => row.horse_no)).size !== runners.length ||
      !equal(identities(inputs), runners)) return unavailable('RUNNER_DIAGNOSIS_MISMATCH');
  const missing = inputs.filter(row => typeof row.score !== 'number' || !Number.isFinite(row.score));
  if (missing.length) return { ...unavailable('INCOMPLETE_FINITE_SCORES'),
    probability_model: { ...model, reason: 'INCOMPLETE_FINITE_SCORES', missing_horse_nos: missing.map(row => row.horse_no) } };
  if (new Set(inputs.map(row => row.score)).size < 2) return unavailable('ALL_SCORES_TIED');

  // Subtract the largest raw score before division. Even finite extreme
  // differences overflowing to -Infinity safely become an exponential of 0.
  const maximum = Math.max(...inputs.map(row => row.score));
  const weights = inputs.map(row => Math.exp((row.score - maximum) / temperature));
  const total = weights.reduce((sum, value) => sum + value, 0);
  const probabilities = weights.map(value => value / total);
  const largest = inputs.findIndex(row => row.score === maximum);
  probabilities[largest] += 1 - probabilities.reduce((sum, value) => sum + value, 0);
  if (!probabilities.every(value => Number.isFinite(value) && value >= 0 && value <= 1)) {
    return unavailable('NUMERIC_PROBABILITY_FAILURE');
  }
  return {
    win_probabilities: Object.fromEntries(inputs.map((row, index) => [String(row.horse_no), probabilities[index]])),
    probability_model: { ...model, status: 'AVAILABLE', reason: null },
  };
}

/**
 * Call once on an unsaved, newly completed local-program record, before the
 * execution checkpoint/forecast ledger is persisted. Never enrich old ledgers
 * or cached executions. The fixed score-to-propensity assumption is untrained.
 */
export function buildLocalWinProbabilities({ record, card, evidence = [], asOf,
  temperature = DEFAULT_WIN_PROBABILITY_TEMPERATURE }) {
  return evaluate({ record, card, evidence, asOf, temperature });
}

/**
 * Recompute recorded probabilities and metadata without rewriting the original.
 * Ledger callers should bind raceId/offAt/runners from the outer ledger. Pass
 * the normalized card as well to recheck the actual specialist input hash.
 */
export function verifyLocalWinProbabilities(record, { raceId, offAt, runners, card, evidence = [] } = {}) {
  try {
    const model = record?.probability_model;
    if (!model || model.schema !== 'prism.local_win_probability/v1' ||
        (raceId !== undefined && raceId !== model.race_id) ||
        (offAt !== undefined && time(offAt) !== time(model.off_at)) ||
        (runners !== undefined && !equal(identities(runners), model.active_runners))) return false;
    const { win_probabilities, probability_model, ...unsaved } = record;
    const retained = record.execution?.replay_input;
    const context = card ?? retained?.card;
    if (!context) return false;
    const sourceEvidence = retained && evidence.length === 0 ? retained.evidence : evidence;
    if (!verifyLocalSpecialistRecord(record, { card: context, evidence: sourceEvidence, scoringOnly: true })) return false;
    if (model.model_version === '1.0.0') {
      // The frozen old model is replayed only with original algorithm inputs.
      // Descriptor-only legacy records remain readable but are not upgraded.
      if (model.implementation_sha256 !== legacyProbability.WIN_PROBABILITY_IMPLEMENTATION_SHA256) return false;
      return legacyProbability.verifyLocalWinProbabilities(record, { raceId, offAt, runners, card: context, evidence: sourceEvidence });
    }
    if (model.model_version !== WIN_PROBABILITY_MODEL_VERSION ||
        model.implementation_sha256 !== WIN_PROBABILITY_IMPLEMENTATION_SHA256) return false;
    const expected = evaluate({ record: unsaved, card: context, evidence: sourceEvidence, asOf: model.created_at,
      temperature: model.parameters?.temperature });
    return equal(expected.win_probabilities, win_probabilities) && equal(expected.probability_model, probability_model);
  } catch {
    return false;
  }
}
