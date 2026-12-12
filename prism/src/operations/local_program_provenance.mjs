import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { getLocalProgramVersion, versionedLocalProgramInput, replayLocalProgram,
  verifyLocalProgramExecution } from './local_specialist_programs.mjs';

const roster = JSON.parse(readFileSync(new URL('../../data/operations/forecast_roster.json', import.meta.url), 'utf8')).forecasters;
const digest = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');
const equal = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const time = value => typeof value === 'string' && /(?:Z|[+-]\d{2}:\d{2})$/.test(value) && Number.isFinite(Date.parse(value))
  ? Date.parse(value) : null;
const MARKS = ['◎', '○', '▲', '△', '☆'];
const SUPPLEMENTAL = { video: '映像・不利の確認記録', stable: '厩舎取材・陣営コメントの評価',
  pedigree: '血統の距離・馬場適性評価', track_bias: '当該開催の馬場バイアスと各馬の適性評価',
  weather: '予報・含水率の観測と各馬の馬場適性評価', workout: '追い切り・調教の評価',
  learning: '各AIの振り返りから時系列検証した予想改善ルールと適用根拠' };

function ordered(rows) {
  return [...rows].sort((a, b) => (a.horse_no ?? 0) - (b.horse_no ?? 0) || String(a.horse_id ?? '').localeCompare(String(b.horse_id ?? '')));
}

function identityRows(rows, card, declarations) {
  if (!declarations) return rows;
  const horses = new Map(card.active_runners.map(h => [h.horse_no, h]));
  return rows.map(({ horse_no, ...row }) => ({ ...row, horse_id: horses.get(horse_no)?.horse_id, horse_no: null }));
}

function decisions(diagnoses, method, card) {
  const ranked = diagnoses.filter(r => r.score !== null).sort((a, b) => b.score - a.score || a.horse_no - b.horse_no);
  const canPick = ['value', 'longshot'].includes(method) ? ranked.length > 0
    : ranked.length >= 2 && ranked[0].score !== ranked.at(-1).score;
  const picks = canPick ? ranked.slice(0, MARKS.length).map((row, index) =>
    ({ horse_no: row.horse_no, horse_name: row.horse_name, mark: MARKS[index] })) : [];
  let skip = canPick ? null : Object.hasOwn(SUPPLEMENTAL, method)
    ? `${SUPPLEMENTAL[method]}が比較できる頭数に届かず見送り。` : '比較できる実測値が不足、または同点のため見送り。';
  if (method === 'value' && picks.length) {
    const expected = diagnoses.find(row => row.horse_no === picks[0].horse_no)?.expected_return_ratio;
    if (!Number.isFinite(expected)) skip = '期待値の比較に必要な全頭の単勝オッズ・能力評価が不足。';
    else if (expected <= 1) skip = '未校正の参考推計で払戻倍率が1を超える単勝候補なし。';
  }
  const numbered = card.active_runners.every(h => Number.isInteger(h.horse_no) && h.horse_no > 0) &&
    (card.entry_stage === 'DRAW_CONFIRMED' || card.entry_stage === undefined && card.active_runners.every(h => Number.isInteger(h.frame_no) && h.frame_no >= 1 && h.frame_no <= 8));
  if (!numbered && !skip) skip = '正式な枠順確定を確認できないため買い目は保留。';
  return { picks, tickets: skip ? [] : [{ type: 'WIN', horse_nos: [picks[0].horse_no], stake_yen: 100 }], skip };
}

// Known historical identities remain inspectable without upgrading missing
// original inputs into an algorithm-replay claim or rewriting their originals.
export function inspectLocalSpecialistRecord(record, { agent, card, evidence, scoringOnly = false } = {}) {
  const fail = (status, reason) => ({ verified: false, status, reason, program_version: record?.execution?.program_version ?? null });
  try {
    agent ??= roster.find(row => row.id === record?.forecaster_id);
    if (!agent || agent.id !== record?.forecaster_id || agent.name !== record?.display_name || agent.method !== record?.execution?.method) {
      return fail('IDENTITY_MISMATCH', 'named specialist and method do not agree');
    }
    const run = record.execution;
    let descriptor;
    try { descriptor = getLocalProgramVersion(agent.method, run.program_version, run.implementation_sha256); }
    catch (error) { return fail(error.message.split(':')[0], error.message); }
    if (!verifyLocalProgramExecution(record) || !equal(run.input_fields, descriptor.input_fields)) {
      return fail('PROGRAM_TRACE_MISMATCH', 'program descriptor mismatch');
    }
    const retained = run.replay_input;
    if (retained) {
      if (retained.schema !== 'prism.local_program_replay_input/v1' || digest(retained) !== run.replay_input_sha256 ||
          retained.as_of !== run.started_at || retained.phase !== run.phase ||
          card && !equal(card, retained.card) || evidence !== undefined && !equal(evidence, retained.evidence)) {
        return fail('REPLAY_INPUT_MISMATCH', 'retained algorithm input changed or differs from caller');
      }
      card ??= retained.card;
      evidence ??= retained.evidence;
    }
    if (!card) return fail(run.program_version === '1.0.0' ? 'LEGACY_DESCRIPTOR_ONLY' : 'REPLAY_INPUT_REQUIRED', 'original normalized racecard required');
    evidence ??= [];
    const started = time(run.started_at), finished = time(run.finished_at), off = time(card.off_at);
    const declarationProgram = run.program_version === '1.0.2';
    const phaseMatches = declarationProgram
      ? run.phase === 'DECLARATIONS' && card.entry_stage === 'DECLARATIONS'
      : ['PRELIMINARY', 'FINAL', 'UPDATE'].includes(run.phase);
    if (!phaseMatches || [started, finished, off].includes(null) ||
        started > finished || finished >= off) {
      return fail('EXECUTION_CLOCK_MISMATCH', 'forecast phase and ordered pre-race execution timestamps required');
    }
    const input = versionedLocalProgramInput(agent.method, run.program_version, card, evidence);
    if (run.input_sha256 !== digest({ program_id: descriptor.program_id, program_version: descriptor.program_version, phase: run.phase, input }) ||
        !equal(run.input_sources, [...new Set([card.official_url, ...evidence.filter(r => r.method === agent.method).map(r => r.source_url)])])) {
      return fail('PROGRAM_INPUT_MISMATCH', 'original program input hash or sources do not agree');
    }
    const replay = replayLocalProgram({ programVersion: run.program_version, implementationSha256: run.implementation_sha256,
      agent, card, evidence, asOf: run.started_at, phase: run.phase });
    const declarationRows = card.entry_stage === 'DECLARATIONS' && record.diagnoses?.every(r => r.horse_no === null);
    const expected = identityRows(replay.diagnoses, card, declarationRows);
    const unmarked = rows => ordered(rows).map(({ mark: _mark, ...row }) => row);
    if (!Array.isArray(record.diagnoses) || !equal(unmarked(record.diagnoses), unmarked(expected))) {
      return fail('PROGRAM_OUTPUT_MISMATCH', 'saved assessments differ from the recorded specialist algorithm');
    }
    if (!scoringOnly) {
      const decision = decisions(replay.diagnoses, agent.method, card);
      const picks = identityRows(decision.picks, card, declarationRows);
      const marks = new Map(picks.map(row => [declarationRows ? row.horse_id : row.horse_no, row.mark]));
      if (!equal(record.picks, picks) || !equal(record.tickets, decision.tickets) || record.skip_reason !== decision.skip ||
          record.diagnoses.some(row => row.mark !== (marks.get(declarationRows ? row.horse_id : row.horse_no) ?? null)) ||
          record.stake_yen !== decision.tickets.length * 100 ||
          record.decision_status !== (picks.length ? 'PREDICTED' : 'PASSED_WITH_REASON') ||
          record.ticket_status !== (decision.tickets.length ? '100_YEN_TICKETS' : 'NO_BET')) {
        return fail('PROGRAM_DECISION_MISMATCH', 'marks, picks, tickets or pass status differ from replay');
      }
    }
    return { verified: true, status: 'ALGORITHM_REPLAY_VERIFIED', program_version: descriptor.program_version,
      implementation_sha256: descriptor.implementation_sha256, input_sha256: run.input_sha256,
      scope: scoringOnly ? 'SCORES_ONLY' : 'SCORES_AND_FORECAST_DECISIONS', predictive_performance: 'UNVALIDATED' };
  } catch (error) { return fail('MALFORMED_REPLAY_EVIDENCE', error.message); }
}

export function verifyLocalSpecialistRecord(record, options = {}) {
  return inspectLocalSpecialistRecord(record, options).verified;
}
