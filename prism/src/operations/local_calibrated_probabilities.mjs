/** Apply only a scoped, chronologically revalidated local learning candidate.
 * The specialist's original scores/probabilities remain immutable baselines.
 * Local hashes establish integrity, never external result-source authenticity.
 */
import { createHash } from 'node:crypto';
import { verifyLocalWinProbabilities } from './local_win_probabilities.mjs';

const stable = value => Array.isArray(value) ? value.map(stable) : value && typeof value === 'object'
  ? Object.fromEntries(Object.keys(value).sort().map(k => [k, stable(value[k])])) : value;
const encode = value => JSON.stringify(stable(value));
const sha = text => createHash('sha256').update(text).digest('hex');
const hash = value => sha(encode(value));
const equal = (a,b) => encode(a) === encode(b);
const time = x => typeof x === 'string' && /(?:Z|[+-]\d{2}:\d{2})$/.test(x) && Number.isFinite(Date.parse(x)) ? Date.parse(x) : NaN;
const need = (ok, why) => { if (!ok) throw new Error('calibration rejected: ' + why); };
const subset = (value, keys) => Object.fromEntries(keys.map(k => [k, value?.[k] ?? null]));
const CONDITIONS = ['authority','venue','surface','distance_m'];
const MODEL = ['schema','model_id','model_version','implementation_sha256','parameters'];
const PROGRAM = ['provider','method','program_id','program_version','implementation_sha256'];
const TEMPERATURES = [.75,1,1.25,1.5,2];
const numericMap = value => value && typeof value === 'object' && !Array.isArray(value) && Object.keys(value).length >= 2 &&
  Object.values(value).every(p => typeof p === 'number' && Number.isFinite(p) && p >= 0 && p <= 1) &&
  Math.abs(Object.values(value).reduce((a,b)=>a+b,0)-1) <= 1e-8;

export function calibrationTarget(record, card) {
  return { conditions: {authority:card.authority,venue:card.venue,surface:card.course?.surface,distance_m:card.course?.distance_m},
    probability_model:subset(record.probability_model,MODEL), source_program:subset(record.execution,PROGRAM) };
}
export function temperatureTransform(probabilities, temperature) {
  need(numericMap(probabilities) && TEMPERATURES.includes(temperature),'invalid probability vector or temperature');
  const logs=Object.fromEntries(Object.entries(probabilities).map(([n,p])=>[n,Math.log(Math.max(p,1e-15))/temperature]));
  const max=Math.max(...Object.values(logs));
  const weights=Object.fromEntries(Object.entries(logs).map(([n,p])=>[n,Math.exp(p-max)]));
  const total=Object.values(weights).reduce((a,b)=>a+b,0);
  return Object.fromEntries(Object.entries(weights).map(([n,p])=>[n,p/total]));
}
function metrics(rows, temperature) {
  let loss=0,brier=0;
  for(const row of rows) {
    const probs=temperatureTransform(row.probabilities,temperature), winners=new Set(row.winner_horse_nos.map(String));
    need(winners.size && [...winners].every(n=>Object.hasOwn(probs,n)),'invalid official winner identities');
    for(const [n,p] of Object.entries(probs)) {
      const label=winners.has(n)?1/winners.size:0;
      loss -= label*Math.log(Math.max(p,1e-15)); brier += (p-label)**2;
    }
  }
  return {log_loss:loss/rows.length,brier_score:brier/rows.length};
}
const close=(a,b)=>typeof a==='number'&&typeof b==='number'&&Number.isFinite(a)&&Math.abs(a-b)<=1e-9;
const sameMetrics=(a,b)=>close(a?.log_loss,b.log_loss)&&close(a?.brier_score,b.brier_score);
function historyFromReview(row) {
  return { feedback_id:row.feedback_id,race_id:row.race_id,available_at:row.available_at,
    forecast_saved_at:row.forecast_saved_at,off_at:row.off_at,forecast_sha256:row.forecast_sha256,
    result_source_sha256:row.result_source_sha256,probabilities:row.baseline_win_probabilities??row.win_probabilities,
    probability_provenance_verified:row.probability_provenance_verified??false,
    winner_horse_nos:row.winner_horse_nos,runner_identities:row.runner_identities??[],
    target_scope:{conditions:row.conditions,probability_model:subset(row.probability_model,MODEL),source_program:subset(row.execution,PROGRAM)} };
}
function validateCandidate(candidate, {agentId,raceId,asOf,target,context}) {
  need(candidate?.schema==='prism.local_temperature_candidate/v2'&&candidate.application_eligible===true&&
    candidate.adopted===true&&candidate.status==='VALIDATED_LOCAL_CALIBRATION','candidate not approved for prospective application');
  const sealed=candidate.canonical_json;
  const unsigned=Object.fromEntries(Object.entries(candidate).filter(([k])=>!['canonical_json','content_sha256'].includes(k)));
  need(typeof sealed==='string'&&sha(sealed)===candidate.content_sha256&&equal(JSON.parse(sealed),unsigned),'candidate integrity');
  need(candidate.agent_id===agentId&&equal(candidate.target_scope,target),'forecaster, condition or model version mismatch');
  need(Object.values(target.conditions).every(v=>v!==null&&v!==undefined)&&
    Object.values(target.probability_model).every(v=>v!==null)&&Object.values(target.source_program).every(v=>v!==null),'incomplete calibration scope');
  need(time(candidate.as_of)<=time(candidate.created_at)&&time(candidate.created_at)<=time(asOf),'candidate adopted after prediction cutoff');
  const rows=candidate.validation_history;
  need(Array.isArray(rows)&&rows.length>=30&&typeof candidate.history_canonical_json==='string'&&
    sha(candidate.history_canonical_json)===candidate.history_sha256&&equal(JSON.parse(candidate.history_canonical_json),rows),'history integrity or fewer than 30 races');
  need(new Set(rows.map(r=>r.race_id)).size===rows.length&&new Set(rows.map(r=>r.feedback_id)).size===rows.length&&
    equal(candidate.race_ids,rows.map(r=>r.race_id))&&equal(candidate.feedback_ids,rows.map(r=>r.feedback_id)),'duplicated or relabelled races');
  for(let i=0;i<rows.length;i++) {
    const row=rows[i], ids=row.runner_identities;
    need(row.race_id!==raceId&&row.probability_provenance_verified===true&&numericMap(row.probabilities)&&equal(row.target_scope,target)&&
      time(row.forecast_saved_at)<time(row.off_at)&&time(row.off_at)<=time(row.available_at)&&time(row.available_at)<=time(candidate.as_of),
      'target/future result leakage or model cohort mismatch');
    need(Array.isArray(ids)&&ids.length===Object.keys(row.probabilities).length&&
      ids.every(r=>typeof r.horse_id==='string'&&r.horse_id&&Number.isInteger(r.horse_no)&&r.horse_name)&&
      new Set(ids.map(r=>r.horse_id)).size===ids.length&&new Set(ids.map(r=>r.horse_no)).size===ids.length&&
      equal(ids.map(r=>String(r.horse_no)).sort(),Object.keys(row.probabilities).sort()),'ambiguous horse identities');
    if(i) need(time(rows[i-1].off_at)<=time(row.off_at),'history must remain chronological');
  }
  if(context) {
    const supplied=new Map(context.reviews.filter(r=>r.agent_id===agentId).map(r=>[r.feedback_id,historyFromReview(r)]));
    need(rows.every(row=>equal(row,supplied.get(row.feedback_id))),'candidate differs from frozen feedback originals');
  }
  need(Number.isInteger(candidate.minimum_train_races)&&candidate.minimum_train_races>=20&&
    Number.isInteger(candidate.minimum_validation_races)&&candidate.minimum_validation_races>=10,'minimum train/holdout safety');
  const split=Math.max(candidate.minimum_train_races,rows.length-Math.max(candidate.minimum_validation_races,Math.floor(rows.length/3)));
  const train=rows.slice(0,split),holdout=rows.slice(split);
  need(train.length>=20&&holdout.length>=10&&candidate.train_races===train.length&&candidate.validation_races===holdout.length&&
    equal(candidate.training_feedback_ids,train.map(r=>r.feedback_id))&&equal(candidate.validation_feedback_ids,holdout.map(r=>r.feedback_id)),
    'train/holdout partition changed');
  need(train.every(r=>time(r.available_at)<Math.min(...holdout.map(v=>time(v.forecast_saved_at)))),'training unavailable before holdout forecasts');
  const selected=[...TEMPERATURES].sort((a,b)=>metrics(train,a).log_loss-metrics(train,b).log_loss||Math.abs(a-1)-Math.abs(b-1))[0];
  const before=metrics(holdout,1),after=metrics(holdout,selected);
  need(candidate.temperature===selected&&sameMetrics(candidate.validation?.baseline,before)&&sameMetrics(candidate.validation?.candidate,after)&&
    after.log_loss<before.log_loss-1e-8&&after.brier_score<=before.brier_score+1e-8,'recomputed holdout did not approve this temperature');
}
function verifyContext(context,record,card,asOf) {
  need(context?.schema==='prism.local_feedback_context/v1'&&context.current_race_id===card.race_id&&
    time(context.as_of)<=time(record.execution.started_at)&&time(context.as_of)<=time(asOf)&&
    (!context.racecard_source_sha256||context.racecard_source_sha256===card.source_sha256)&&
    Array.isArray(context.reviews)&&Array.isArray(context.validated_calibration_candidates),'feedback cutoff or race/card binding');
  need(context.reviews.every(r=>r.race_id!==card.race_id&&time(r.available_at)<=time(context.as_of)), 'same-race or future feedback');
}
export function applyValidatedLocalCalibration(record,{card,priorFeedback,asOf}) {
  if(!priorFeedback) return record;
  verifyContext(priorFeedback,record,card,asOf);
  const candidates=priorFeedback.validated_calibration_candidates.filter(c=>c.agent_id===record.forecaster_id&&c.adopted===true&&c.application_eligible===true);
  if(!candidates.length||!record.win_probabilities) return record;
  need(record.saved_at===undefined&&record.content_sha256===undefined&&!record.local_calibration,'saved forecasts must never be retrofitted');
  need(verifyLocalWinProbabilities(record,{card}),'original probability provenance');
  const target=calibrationTarget(record,card);
  const matching=candidates.filter(c=>equal(c.target_scope,target)).sort((a,b)=>time(b.created_at)-time(a.created_at));
  if(!matching.length) return record;
  const candidate=matching[0];
  validateCandidate(candidate,{agentId:record.forecaster_id,raceId:card.race_id,asOf:priorFeedback.as_of,target,context:priorFeedback});
  const runners=card.active_runners.map(({horse_no,horse_id,horse_name})=>({horse_no,horse_id,horse_name})).sort((a,b)=>a.horse_no-b.horse_no);
  need(runners.every(r=>typeof r.horse_id==='string'&&r.horse_id)&&new Set(runners.map(r=>r.horse_id)).size===runners.length,'stable target horse identities required');
  const adjusted=temperatureTransform(record.win_probabilities,candidate.temperature);
  const application={schema:'prism.local_calibration_application/v1',status:'APPLIED',candidate,
    applied_at:asOf,race_id:card.race_id,forecaster_id:record.forecaster_id,off_at:card.off_at,
    target_scope:target,active_runners:runners,baseline_win_probabilities:record.win_probabilities,
    baseline_probability_model:record.probability_model,applied_win_probabilities:adjusted,
    feedback_as_of:priorFeedback.as_of,feedback_context_sha256:hash(priorFeedback),
    source_database_sha256:priorFeedback.source_database_sha256??null,
    policy:'APPROVED_PAST_CALIBRATION_ONLY_NO_REPLACEMENT_OF_BASELINE_OR_ADOPTION_OF_SCORES'};
  application.canonical_json=encode(application);application.application_sha256=sha(application.canonical_json);
  return {...record,applied_win_probabilities:adjusted,local_calibration:application,
    execution:{...record.execution,learning_context:{...record.execution.learning_context,
      applied_rule_count:1,usage:'VALIDATED_CALIBRATION_APPLIED',candidate_id:candidate.id,
      application_sha256:application.application_sha256}}};
}
export function verifyAppliedLocalCalibration(record,{raceId,offAt,runners,card,priorFeedback,savedAt}={}) {
  try {
    const app=record.local_calibration;
    if(!app&&!Object.hasOwn(record,'applied_win_probabilities')) return (record.execution?.learning_context?.applied_rule_count??0)===0&&
      record.execution?.learning_context?.usage!=='VALIDATED_CALIBRATION_APPLIED';
    const unsigned=Object.fromEntries(Object.entries(app).filter(([k])=>!['canonical_json','application_sha256'].includes(k)));
    need(app.schema==='prism.local_calibration_application/v1'&&app.status==='APPLIED'&&typeof app.canonical_json==='string'&&sha(app.canonical_json)===app.application_sha256&&
      equal(JSON.parse(app.canonical_json),unsigned),'application integrity');
    need((raceId===undefined||raceId===app.race_id)&&(offAt===undefined||time(offAt)===time(app.off_at))&&
      app.forecaster_id===record.forecaster_id&&time(app.feedback_as_of)<=time(record.execution.started_at)&&
      time(record.execution.finished_at)<=time(app.applied_at)&&app.applied_at===record.probability_model?.created_at&&
      time(app.applied_at)<time(app.off_at)&&(savedAt===undefined||time(app.applied_at)<=time(savedAt))&&
      equal(record.win_probabilities,app.baseline_win_probabilities)&&
      equal(record.probability_model,app.baseline_probability_model),'application forecast binding');
    const boundCard=card??record.execution?.replay_input?.card;
    need(verifyLocalWinProbabilities(record,{raceId,offAt,runners,card:boundCard}),'raw probabilities changed');
    if(runners) need(equal(runners.map(r=>({horse_no:r.horse_no,horse_name:r.horse_name})).sort((a,b)=>a.horse_no-b.horse_no),
      app.active_runners.map(({horse_no,horse_name})=>({horse_no,horse_name}))),'active field changed');
    if(boundCard) {
      need(equal(calibrationTarget(record,boundCard),app.target_scope),'target condition/model scope');
      need(equal(boundCard.active_runners.map(({horse_no,horse_id,horse_name})=>({horse_no,horse_id,horse_name})).sort((a,b)=>a.horse_no-b.horse_no),
        app.active_runners),'target horse identities');
    }
    if(priorFeedback) {
      verifyContext(priorFeedback,record,boundCard,app.applied_at);
      need(hash(priorFeedback)===app.feedback_context_sha256,'feedback context changed');
    }
    validateCandidate(app.candidate,{agentId:record.forecaster_id,raceId:app.race_id,asOf:app.feedback_as_of,target:app.target_scope,context:priorFeedback});
    const expected=temperatureTransform(record.win_probabilities,app.candidate.temperature);
    need(equal(record.applied_win_probabilities,app.applied_win_probabilities)&&
      equal(Object.keys(expected).sort(),Object.keys(record.applied_win_probabilities).sort())&&
      Object.keys(expected).every(n=>close(expected[n],record.applied_win_probabilities[n]))&&
      record.execution.learning_context.applied_rule_count===1&&
      record.execution.learning_context.usage==='VALIDATED_CALIBRATION_APPLIED'&&
      record.execution.learning_context.candidate_id===app.candidate.id&&
      record.execution.learning_context.application_sha256===app.application_sha256,'applied output or history changed');
    return true;
  } catch{return false;}
}
