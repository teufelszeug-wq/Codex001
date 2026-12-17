import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import * as legacy from './local_specialist_programs_v1_0_0.mjs';

const sha = value => createHash('sha256').update(typeof value === 'string' ? value : JSON.stringify(value)).digest('hex');
const SOURCE_SHA256 = sha(readFileSync(new URL(import.meta.url), 'utf8'));
const VERSION = '1.0.1';
const DAY = 86_400_000;
const finite = value => typeof value === 'number' && Number.isFinite(value);
const mean = values => values.length ? values.reduce((total, value) => total + value, 0) / values.length : null;
const clamp = value => finite(value) ? Math.max(0, Math.min(100, value)) : null;
const weighted = terms => {
  const valid = terms.filter(([value]) => finite(value));
  return valid.length ? valid.reduce((sum, [value, weight]) => sum + value * weight, 0) /
    valid.reduce((sum, [, weight]) => sum + weight, 0) : null;
};
const form = run => Number.isInteger(run.finish) && Number.isInteger(run.field_size) &&
  run.field_size > 1 && run.finish > 0 && run.finish <= run.field_size
  ? 100 * (run.field_size - run.finish) / (run.field_size - 1) : null;
const formMean = runs => mean(runs.map(form).filter(finite));
const ratingScore = value => finite(value) ? clamp(2 * (value - 75)) : null;
const keyName = value => value?.replace(/\s/g, '') ?? null;
const fmt = value => finite(value) ? value.toFixed(1) : '未取得';
const assessment = (score, reason, source) => ({ score: clamp(score), reason, source_ref: source ?? null });
const missing = message => assessment(null, message, null);
const sameSurface = (card, horse) => horse.history.filter(run => run.surface === card.course.surface);
const nearby = (card, runs) => runs.filter(run => finite(run.distance_m) && Math.abs(run.distance_m - card.course.distance_m) <= 200);
const official = (card, score, reason) => assessment(score, reason, card.official_url);
const evidenceFor = (evidence, method, horse) => evidence.find(row => row.method === method && row.horse_no === horse.horse_no);
const components = (evidence, method, horse, fields) => {
  const item = evidenceFor(evidence, method, horse);
  return item && fields.every(field => finite(item.components?.[field]) && item.components[field] >= 0 && item.components[field] <= 100) ? item : null;
};

function editorial(card, horse) {
  const runs = sameSurface(card, horse);
  return official(card, weighted([[ratingScore(horse.official_rating), 5], [formMean(runs.slice(0, 3)), 3], [formMean(nearby(card, runs)), 2]]),
    `公式評価${fmt(horse.official_rating)}、近3走と距離実績を総合した本紙の参考評価。`);
}
function reporter(card, horse) {
  const runs = sameSurface(card, horse);
  return official(card, weighted([[runs[0] ? form(runs[0]) : null, 4], [formMean(nearby(card, runs)), 3], [ratingScore(horse.official_rating), 1]]),
    `前走の内容と今回に近い距離の実績を中心に比較。直接取材・映像の確認は別資料が必要。`);
}
function statistics(card, horse) {
  const ratings = sameSurface(card, horse).map(run => run.rating).filter(finite);
  if (ratings.length < 2) return missing('安定性を比較する同馬場の過去レーティングが2件未満。');
  const average = mean(ratings), deviation = Math.sqrt(mean(ratings.map(value => (value - average) ** 2)));
  return official(card, ratingScore(average - deviation / 2), `過去${ratings.length}走の平均評価${fmt(average)}、ばらつき${fmt(deviation)}を控除。勝率校正は未実施。`);
}
function ability(card, horse) {
  const ratings = sameSurface(card, horse).map(run => run.rating).filter(finite);
  const best = ratings.length ? Math.max(...ratings) : null;
  return official(card, weighted([[ratingScore(horse.official_rating), 3], [ratingScore(best), 1]]),
    `公式評価${fmt(horse.official_rating)}と同馬場の最高評価${fmt(best)}を比較。馬体観察は未評価。`);
}
function course(card, horse) {
  const distanceRuns = nearby(card, sameSurface(card, horse));
  const courseRuns = distanceRuns.filter(run => run.venue === card.venue);
  return official(card, weighted([[formMean(courseRuns), 4], [formMean(distanceRuns), 1]]),
    `${card.venue}の近距離実走${courseRuns.length}件、他場を含む近距離実走${distanceRuns.length}件。コース形状の効果を直接推定した値ではない。`);
}
function jockey(card, horse) {
  const rides = sameSurface(card, horse).filter(run => keyName(run.jockey_name) && keyName(run.jockey_name) === keyName(horse.jockey_name));
  return official(card, formMean(rides), `${horse.jockey_name ?? '騎手未確認'}と当該馬の掲載済み同馬場実績${rides.length}件を比較。騎手全体の能力評価とは区別。`);
}
function position(card, horse) {
  const runs = sameSurface(card, horse).filter(run => Number.isInteger(run.first_call) && run.first_call > 0 && run.first_call <= run.field_size && run.field_size > 1);
  return official(card, mean(runs.map(run => 100 * (run.field_size - run.first_call) / (run.field_size - 1))),
    `最初の通過地点までの位置取り${runs.length}走を比較。発馬反応そのものを計測した値ではない。`);
}
function pace(card, horse) {
  const coverage = card.active_runners.filter(other => sameSurface(card, other).some(run => Number.isInteger(run.first_call))).length;
  if (coverage < Math.ceil(card.active_runners.length * 0.6)) return missing('展開比較に必要な通過順位が全頭の60%に届かない。');
  const leaders = card.active_runners.filter(other => sameSurface(card, other).slice(0, 3).some(run => run.first_call === 1)).length;
  const positionValue = position(card, horse).score;
  const recentForm = formMean(sameSurface(card, horse).slice(0, 3));
  const score = finite(positionValue) && finite(recentForm) ? recentForm * 0.65 + (leaders >= 3 ? 100 - positionValue : positionValue) * 0.35 : null;
  return official(card, score, `先頭通過歴のある馬${leaders}頭。先行争いと当該馬の序盤位置の組合せを比較。ペースの確率校正は未実施。`);
}
function sectional(card, horse) {
  const times = nearby(card, sameSurface(card, horse)).map(run => run.last_3f).filter(value => finite(value) && value > 0);
  return official(card, times.length ? 100 - 5 * (mean(times) - 30) : null,
    `同馬場・距離差200m以内の上がり${times.length}件、平均${fmt(mean(times))}秒。馬場・レース展開による補正は未実施。`);
}
function state(card, horse) {
  const runs = sameSurface(card, horse), last = runs[0];
  const days = last ? (Date.parse(card.race_date) - Date.parse(last.date)) / DAY : null;
  return official(card, finite(days) && last && finite(form(last)) ? weighted([[form(last), 2], [Math.max(0, 100 - Math.abs(days - 35)), 1]]) : null,
    `直近の同馬場実戦から${fmt(days)}日。前走内容と間隔の参考式であり、実際の調整過程は未確認。`);
}
function value(card, horse) {
  if (!card.active_runners.every(other => finite(other.win_odds) && other.win_odds > 1 && finite(editorial(card, other).score))) {
    return missing('期待値比較に必要な全頭の単勝オッズ・本紙評価が揃わない。');
  }
  const mass = card.active_runners.map(other => Math.exp((editorial(card, other).score - 75) / 12));
  const index = card.active_runners.findIndex(other => other.horse_no === horse.horse_no);
  const probability = mass[index] / mass.reduce((sum, amount) => sum + amount, 0);
  const ratio = probability * horse.win_odds;
  return { ...official(card, ratio * 25, `未校正の参考勝率${(100 * probability).toFixed(1)}%、単勝${horse.win_odds}倍、試算払戻倍率${ratio.toFixed(2)}。`), reference_probability: probability, expected_return_ratio: ratio };
}
function longshot(card, horse) {
  if (!finite(horse.win_odds)) return missing('人気の盲点を比較する単勝オッズが未取得。');
  if (horse.win_odds < 10) return missing('単勝10倍未満のため穴馬候補の対象外。');
  const runs = sameSurface(card, horse);
  return official(card, weighted([[formMean(nearby(card, runs)), 4], [formMean(runs.slice(0, 3)), 3], [ratingScore(horse.official_rating), 3]]),
    `単勝${horse.win_odds}倍の人気薄を対象に距離実績と近走内容を比較。`);
}
function pedigree(card, horse) {
  const sire = horse.pedigree?.sire;
  if (!sire) return missing('父名が未取得のため血統比較を見送り。');
  const relatives = card.active_runners.filter(other => other.horse_no !== horse.horse_no && other.pedigree?.sire === sire);
  const runs = relatives.flatMap(other => nearby(card, sameSurface(card, other)));
  return runs.length >= 2 ? official(card, formMean(runs), `父${sire}の別出走馬による近距離実績${runs.length}件。少数の同父比較であり産駒全体の評価ではない。`)
    : missing(`父${sire}の当該馬を除く近距離比較例が2件未満。`);
}
function video(card, horse, evidence) {
  const item = components(evidence, 'video', horse, ['start', 'trip', 'response']);
  if (!item || !['PARTIAL_CONFIRMED', 'FULL_CONFIRMED', 'PARTIAL_VIEWED', 'FULL_VIEWED'].includes(item.observation_status) ||
      !finite(item.video_interval?.start_seconds) || !finite(item.video_interval?.end_seconds) ||
      item.video_interval.start_seconds < 0 || item.video_interval.end_seconds <= item.video_interval.start_seconds) {
    return missing('映像の確認区間と発馬・進路・反応の観察評価が揃わず見送り。ページ発見だけでは採点しない。');
  }
  return assessment(weighted([[item.components.start, 2], [item.components.trip, 3], [item.components.response, 5]]), `確認済み映像の発馬・進路・追い出しへの反応を比較。${item.reason}`, item.source_url);
}
function stable(card, horse, evidence) {
  const item = components(evidence, 'stable', horse, ['condition', 'specificity', 'reliability']);
  if (!item) return missing('陣営コメントの状態・具体性・情報信頼性を分けた取材評価が未取得。');
  return assessment(item.components.condition * (0.5 + item.components.reliability / 200) - (100 - item.components.specificity) / 10,
    `コメントの具体性と出典信頼性で状態評価を調整。${item.reason}`, item.source_url);
}
function trackBias(card, horse, evidence) {
  const item = components(evidence, 'track_bias', horse, ['lane_fit', 'style_fit', 'sample_reliability']);
  if (!item) return missing('当該開催の内外・脚質適合と観測信頼性が揃わず見送り。');
  return assessment(50 + (weighted([[item.components.lane_fit, 3], [item.components.style_fit, 2]]) - 50) * item.components.sample_reliability / 100,
    `開催別の内外・脚質の適合を観測信頼性に応じて調整。${item.reason}`, item.source_url);
}
function weather(card, horse, evidence) {
  const item = components(evidence, 'weather', horse, ['wet_fit', 'forecast_wetness', 'forecast_reliability']);
  if (!item) return missing('予報の湿潤度・予報信頼性と当該馬の湿潤適性が揃わず見送り。');
  if (card.course.surface === 'BANEI' && (!finite(item.components.light_track_fit) ||
      item.components.light_track_fit < 0 || item.components.light_track_fit > 100)) {
    return missing('ばんえいの含水増加は軽馬場となるため、通常の湿潤適性ではなく軽馬場適性の別入力が必要。');
  }
  const preference = card.course.surface === 'BANEI' ? item.components.light_track_fit : item.components.wet_fit;
  const fit = 100 - Math.abs(preference - item.components.forecast_wetness);
  return assessment(50 + (fit - 50) * item.components.forecast_reliability / 100,
    `予報と馬場適性の一致度を信頼性で調整。ばんえいは含水増加が軽馬場となる別特性の入力を必要とする。${item.reason}`, item.source_url);
}
function workout(card, horse, evidence) {
  const item = components(evidence, 'workout', horse, ['clock', 'movement', 'load']);
  if (!item) return missing('調教の時計・動き・負荷を分離した比較資料が未取得。');
  return assessment(weighted([[item.components.clock, 4], [item.components.movement, 4], [item.components.load, 2]]),
    `調教条件を揃えた時計・動き・負荷の評価を比較。${item.reason}`, item.source_url);
}
function learning(card, horse, evidence) {
  const item = evidenceFor(evidence, 'learning', horse);
  if (!item || !item.learning_validation || item.learning_validation.status !== 'HOLDOUT_VALIDATED' ||
      !Number.isInteger(item.learning_validation.races) || item.learning_validation.races < 1 ||
      !finite(item.learning_validation.brier_improvement) || !finite(item.learning_validation.log_loss_improvement) ||
      !finite(item.components?.base) || !finite(item.components?.adjustment)) {
    return missing('時系列の検証結果と採用済み改善ルールの適用根拠が揃わず見送り。');
  }
  const gain = Math.min(item.learning_validation.brier_improvement, item.learning_validation.log_loss_improvement);
  if (gain <= 0) return missing('検証期間で確率誤差の改善が揃わず、改善候補の採用を見送り。');
  return assessment(item.components.base + Math.max(-5, Math.min(5, item.components.adjustment)),
    `時系列検証${item.learning_validation.races}競走を通過した改善規則を最大5点まで適用。${item.reason}`, item.source_url);
}

// Each registry entry binds a different function and a dependency projection.
const programs = {
  editorial: [editorial, ['official_rating', 'history.finish', 'history.field_size', 'history.surface', 'history.distance_m']],
  reporter: [reporter, ['official_rating', 'history.date', 'history.finish', 'history.field_size', 'history.surface', 'history.distance_m']],
  statistics: [statistics, ['history.surface', 'history.rating']],
  ability: [ability, ['official_rating', 'history.surface', 'history.rating']],
  course: [course, ['history.surface', 'history.venue', 'history.distance_m', 'history.finish', 'history.field_size']],
  jockey: [jockey, ['jockey_name', 'history.surface', 'history.jockey_name', 'history.finish', 'history.field_size']],
  pace: [pace, ['history.surface', 'history.first_call', 'history.finish', 'history.field_size']],
  position: [position, ['history.surface', 'history.first_call', 'history.field_size']],
  sectional: [sectional, ['history.surface', 'history.distance_m', 'history.last_3f']],
  state: [state, ['history.surface', 'history.date', 'history.finish', 'history.field_size']],
  value: [value, ['win_odds', 'official_rating', 'history.finish', 'history.field_size', 'history.surface', 'history.distance_m']],
  longshot: [longshot, ['win_odds', 'official_rating', 'history.finish', 'history.field_size', 'history.surface', 'history.distance_m']],
  pedigree: [pedigree, ['pedigree.sire', 'history.surface', 'history.distance_m', 'history.finish', 'history.field_size']],
  video: [video, ['evidence.video.start', 'evidence.video.trip', 'evidence.video.response', 'evidence.video.observation_status']],
  stable: [stable, ['evidence.stable.condition', 'evidence.stable.specificity', 'evidence.stable.reliability']],
  track_bias: [trackBias, ['evidence.track_bias.lane_fit', 'evidence.track_bias.style_fit', 'evidence.track_bias.sample_reliability']],
  weather: [weather, ['evidence.weather.wet_fit', 'evidence.weather.forecast_wetness', 'evidence.weather.forecast_reliability']],
  workout: [workout, ['evidence.workout.clock', 'evidence.workout.movement', 'evidence.workout.load']],
  learning: [learning, ['evidence.learning.base', 'evidence.learning.adjustment', 'evidence.learning.learning_validation']],
};

export function getLocalProgram(method) {
  const entry = programs[method];
  if (!entry) throw new Error('unknown local specialist program: ' + method);
  return { program_id: `prism-specialist-${method}`, program_version: VERSION,
    implementation_sha256: sha({ source: SOURCE_SHA256, function: entry[0].toString(), fields: entry[1] }),
    input_fields: [...entry[1]], validation: { level: 'STRUCTURAL_REGRESSION',
      predictive_performance: 'UNVALIDATED', calibrated_win_probability: false } };
}

// Historical receipts resolve to their exact archived algorithm. They are
// never relabelled with the current implementation or version.
export function getLocalProgramVersion(method, version, implementation) {
  const module = version === VERSION ? { getLocalProgram } : version === '1.0.0' ? legacy : null;
  if (!module) throw new Error('UNKNOWN_LOCAL_PROGRAM_VERSION:' + version);
  const descriptor = module.getLocalProgram(method);
  if (implementation !== undefined && descriptor.implementation_sha256 !== implementation) {
    throw new Error('UNKNOWN_LOCAL_PROGRAM_IMPLEMENTATION:' + implementation);
  }
  return descriptor;
}

export function replayLocalProgram({ programVersion, implementationSha256, ...args }) {
  getLocalProgramVersion(args.agent.method, programVersion, implementationSha256);
  return programVersion === '1.0.0' ? legacy.executeLocalProgram(args) : executeLocalProgram(args);
}

export function versionedLocalProgramInput(method, version, card, evidence = []) {
  getLocalProgramVersion(method, version);
  return version === '1.0.0' ? legacy.localProgramInput(method, card, evidence) : localProgramInput(method, card, evidence);
}

export function localProgramInput(method, card, evidence = []) {
  const fields = programs[method]?.[1];
  if (!fields) throw new Error('unknown local specialist program: ' + method);
  const horseFields = fields.filter(field => !field.startsWith('history.') && !field.startsWith('evidence.'));
  const historyFields = fields.filter(field => field.startsWith('history.')).map(field => field.slice(8));
  const select = (value, path) => path.split('.').reduce((found, key) => found?.[key], value) ?? null;
  return { race_id: card.race_id, race_date: card.race_date, course: card.course, venue: card.venue,
    official_url: card.official_url, source_sha256: card.source_sha256,
    runners: card.active_runners.map(horse => ({ horse_no: horse.horse_no, horse_name: horse.horse_name,
      ...Object.fromEntries(horseFields.map(field => [field, select(horse, field)])),
      ...(historyFields.length ? { history: horse.history.map(run => Object.fromEntries(historyFields.map(field => [field, run[field] ?? null]))) } : {}) })),
    evidence: evidence.filter(row => row.method === method),
  };
}

function validateInputs(card, evidence, asOf) {
  const validTime = value => typeof value === 'string' && /(?:Z|[+-]\d{2}:\d{2})$/.test(value) && finite(Date.parse(value));
  const cutoff = Date.parse(asOf), off = Date.parse(card.off_at);
  if (!validTime(asOf) || !validTime(card.off_at) || !validTime(card.captured_at) ||
      cutoff >= off || !Array.isArray(card.active_runners) || !card.active_runners.length ||
      new URL(card.official_url).protocol !== 'https:' || !/^\d{4}-\d{2}-\d{2}$/.test(card.race_date)) {
    throw new Error('local program requires sourced pre-race inputs and a valid clock');
  }
  if (Date.parse(card.captured_at) > cutoff) throw new Error('local program racecard is not available yet');
  for (const horse of card.active_runners) for (const run of horse.history ?? []) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(run.date) || run.date >= card.race_date ||
        (run.available_at !== undefined && (!validTime(run.available_at) || Date.parse(run.available_at) > cutoff))) {
      throw new Error('local program prior result leaks target or future race');
    }
  }
  for (const row of evidence) {
    if (new URL(row.source_url).protocol !== 'https:' || !validTime(row.available_at) || Date.parse(row.available_at) > cutoff) {
      throw new Error('local program evidence is unavailable or lacks a source');
    }
    const validated = row.learning_validation;
    if (validated && (!validTime(validated.validated_at) || Date.parse(validated.validated_at) > cutoff ||
        !/^\d{4}-\d{2}-\d{2}$/.test(validated.last_race_date) || validated.last_race_date >= card.race_date)) {
      throw new Error('local program learning validation leaks future information');
    }
  }
}

export function executeLocalProgram({ agent, card, evidence = [], asOf, phase = 'PRELIMINARY' }) {
  if (!['PRELIMINARY', 'FINAL', 'UPDATE'].includes(phase)) throw new Error('unknown local program forecast phase');
  validateInputs(card, evidence, asOf);
  const descriptor = getLocalProgram(agent.method), input = localProgramInput(agent.method, card, evidence);
  const evaluate = programs[agent.method][0];
  const diagnoses = card.active_runners.map(horse => {
    const value = evaluate(card, horse, evidence);
    return { ...value, score: finite(value.score) ? Number(value.score.toFixed(4)) : null,
      horse_no: horse.horse_no, horse_name: horse.horse_name, mark: null };
  });
  const replayInput = { schema: 'prism.local_program_replay_input/v1', card: structuredClone(card),
    evidence: structuredClone(evidence), as_of: asOf, phase };
  return { diagnoses, trace: { ...descriptor, input_sha256: sha({ program_id: descriptor.program_id,
    program_version: descriptor.program_version, phase, input }), input_sources: [...new Set([
      card.official_url, ...evidence.filter(row => row.method === agent.method).map(row => row.source_url)])],
    replay_input: replayInput, replay_input_sha256: sha(replayInput) } };
}

export function verifyLocalProgramTrace(record) {
  const run = record?.execution;
  if (record?.mode !== 'independent_specialist_program' || record?.independent_execution !== true || run?.provider !== 'local_program') return false;
  try {
    const expected = getLocalProgramVersion(run.method, run.program_version, run.implementation_sha256);
    return run.program_id === expected.program_id && /^[a-f0-9]{64}$/.test(run.input_sha256) &&
      run.validation?.level === expected.validation.level && run.validation?.predictive_performance === 'UNVALIDATED';
  } catch { return false; }
}

export const verifyLocalProgramExecution = verifyLocalProgramTrace;
export const LOCAL_PROGRAMS_SHA256 = sha(Object.keys(programs).sort().map(getLocalProgram));
export function listLocalPrograms() { return Object.keys(programs).map(getLocalProgram); }
