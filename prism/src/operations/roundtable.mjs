import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { isDeepStrictEqual } from 'node:util';
import { FORECAST_CONTRACT_SHA256, FORECAST_CONTRACT_VERSION, getForecasterContract } from './forecaster_contracts.mjs';

const EDITOR = 'PRISM-EDITOR-01';
const REPORTER = 'RIO-REPORTER-01';
const REGISTRY_SOURCE = 'https://app.notion.com/p/e4615cdcad494bf7a177c7708b5fe627';
const PROVENANCE_SCHEMA = 'prism.roundtable_character_provenance/v1';
const EVIDENCE_PROVENANCE_SCHEMA = 'prism.roundtable_evidence_provenance/v2';
const sha256 = value => createHash('sha256').update(value).digest('hex');
const compact = value => value?.replace(/\s/g, '');
const offsetTime = value => typeof value === 'string' && /(?:Z|[+-]\d{2}:\d{2})$/.test(value) && Number.isFinite(Date.parse(value));
function snapshot(filename) {
  const bytes = readFileSync(new URL(`../../data/operations/${filename}`, import.meta.url));
  return { data: JSON.parse(bytes), ref: { path: `prism/data/operations/${filename}`, sha256: sha256(bytes) } };
}
const profiles = snapshot('character_profiles_20261129.json');
const roles = snapshot('character_roles_20261123.json');
const contracts = snapshot('forecaster_contracts.json');
const SETTINGS_VERSION = sha256(JSON.stringify({ profiles: profiles.ref, roles: roles.ref,
  contract_version: FORECAST_CONTRACT_VERSION, contract_sha256: FORECAST_CONTRACT_SHA256 }));

function cachedSourceAccess(value = {}) {
  const fields = ['mode', 'live_status', 'observed_at', 'error_code', 'evidence_ref'];
  if (!value || typeof value !== 'object' || Array.isArray(value) || Object.keys(value).some(key => !fields.includes(key))) {
    throw new Error('roundtable character source access must describe the cached source accurately');
  }
  const result = { mode: 'CACHE_REUSED', live_status: 'NOT_RECHECKED', observed_at: null,
    error_code: null, evidence_ref: null, ...value };
  if (result.mode !== 'CACHE_REUSED' || !['NOT_RECHECKED', 'REAUTH_REQUIRED'].includes(result.live_status) ||
      (result.observed_at !== null && !offsetTime(result.observed_at)) ||
      (result.live_status === 'REAUTH_REQUIRED'
        ? result.error_code !== 'UNAUTHORIZED' || typeof result.evidence_ref !== 'string' || !result.evidence_ref.trim()
        : result.error_code !== null || result.observed_at !== null || result.evidence_ref !== null)) {
    throw new Error('roundtable character source access must describe the cached source accurately');
  }
  return result;
}

function characterRegistry(roster, sourceAccess) {
  const access = cachedSourceAccess(sourceAccess);
  const participants = [roster.facilitator, ...roster.forecasters].map(person => {
    const contract = person.id === EDITOR ? contracts.data.facilitator : getForecasterContract(person);
    const profile = profiles.data.profiles.find(row => row.id === person.id);
    const role = roles.data.rows.find(row => row.url === contract.canonical_source);
    if (!profile || (person.id !== 'HONSHI' && (!role ||
        compact(role['名前']) !== compact(person.name) || profile.source_page !== role.url))) {
      throw new Error(`roundtable character has no matching canonical cache: ${person.id}`);
    }
    const canonicalRole = role?.['会議上の役割'] ?? contract.canonical_role;
    const provenance = {
      schema: PROVENANCE_SCHEMA, canonical_page_url: contract.canonical_source,
      settings_version: SETTINGS_VERSION, profile_status: profile.profile_status,
      canonical_role: canonicalRole, voice_status: contract.persona.voice_status,
      confirmed_voice: contract.persona.voice,
      profile_snapshot: { ...profiles.ref, source_checked_at: profiles.data.source_checked_at },
      role_snapshot: role ? { ...roles.ref, captured_at: roles.data.captured_at } : null,
      operational_contract: { ...contracts.ref, version: FORECAST_CONTRACT_VERSION,
        content_sha256: FORECAST_CONTRACT_SHA256 },
      source_access: structuredClone(access),
    };
    return { id: person.id, speaker_id: person.id, name: person.name,
      specialty: role?.['専門領域'] ?? person.specialty ?? canonicalRole,
      role: role?.['分類'] ?? person.role ?? (person.id === 'HONSHI' ? '本紙' : contract.role),
      profile_status: profile.profile_status, character_provenance: provenance };
  });
  return { schema: 'prism.roundtable_character_registry/v1', version: sha256(JSON.stringify(roster)),
    settings_version: SETTINGS_VERSION, source: REGISTRY_SOURCE, source_access: access, participants };
}
const SURFACES = { TURF: '芝', DIRT: 'ダート', JUMP: '障害', BANEI: 'ばんえい' };
const DIRECTIONS = { LEFT: '左回り', RIGHT: '右回り', STRAIGHT: '直線' };
const TICKETS = {
  WIN: '単勝', PLACE: '複勝', QUINELLA: '馬連', EXACTA: '馬単',
  WIDE: 'ワイド', TRIO: '三連複', TRIFECTA: '三連単',
};
const CORE_TOPICS = ['DIAGNOSIS', 'COURSE', 'INFORMATION', 'CASE', 'BETS'];
const EXTRA_TOPICS = {
  PEDIGREE: { title: '血統と距離適性', methods: ['pedigree', 'course', 'ability'],
    question: '血統の見立てと、実際にこの距離を走った記録は一致していますか？',
    closing: '血統からの期待と実走で確かめた適性を分け、資料が薄い馬は保留のまま残します。' },
  RIDER: { title: '騎手と位置取り', methods: ['jockey', 'position', 'pace'],
    question: '騎手との実績と、今回取りたい位置をどう結び付けますか？',
    closing: '過去の通過順は発馬そのものの計測ではありません。出遅れや乗り替わりの未確認事項は結論に混ぜません。' },
  RISK: { title: '人気・穴馬と買い方', methods: ['value', 'longshot', 'statistics'],
    question: '勝ちそうな馬と、今の価格で買いたい馬は分けて考えられますか？',
    closing: '未校正の勝率や取得時点のオッズから利益を保証しません。見送りも買い方の結論として残します。' },
};

export function runnerKey(horse) {
  return horse?.horse_no ?? horse?.horse_id;
}

function statement(turns, speaker, text, { record, horse, reply, kind } = {}) {
  const turn = {
    turn_id: turns.length + 1, speaker_id: speaker.id, name: speaker.name, text,
    character_id: speaker.id, generation_mode: 'PROGRAM_ASSEMBLED',
    character_provenance: structuredClone(speaker.character_provenance),
    ...(record ? { execution_id: record.execution_id } : {}),
    ...(horse?.horse_no ? { horse_no: horse.horse_no } : horse ? { horse_id: horse.horse_id } : {}),
    ...(reply ? { responds_to: reply.turn_id } : {}),
    ...(kind ? { kind } : {}),
  };
  turns.push(turn);
  return turn;
}

function describeHorse(horse) {
  return horse.horse_no ? `${horse.horse_no}番${horse.horse_name}` : horse.horse_name;
}

function diagnosis(record, identity) {
  return record.diagnoses.find(row => runnerKey(row) === identity);
}

function readerReason(reason) {
  return reason.replaceAll('同馬場', '同じ馬場種別').replaceAll('着順指数', '着順の参考評価')
    .replaceAll('序盤位置指数', '序盤の位置取りの参考評価');
}

function ticketText(tickets, horses) {
  return tickets.map(ticket => {
    const names = ticket.horse_nos.map(number => describeHorse(horses.get(number)));
    return `${TICKETS[ticket.type]} ${names.join('・')} ${ticket.stake_yen}円`;
  }).join('、');
}

function selectVoice(records, horse, home, used) {
  const identity = runnerKey(horse);
  const specialists = records.filter(record => !['HONSHI', REPORTER].includes(record.forecaster_id) &&
    Number.isFinite(diagnosis(record, identity)?.score));
  const byUse = candidates => [...candidates].sort((a, b) =>
    (used.get(a.forecaster_id) ?? 0) - (used.get(b.forecaster_id) ?? 0))[0];
  return byUse(specialists.filter(record => runnerKey(record.picks[0]) === identity)) ??
    byUse(specialists.filter(record => record.picks.some(pick => runnerKey(pick) === identity))) ??
    byUse(specialists) ?? home;
}

function evidenceBasis(initial, turn, withSourceIds = false) {
  const basis = {
    kind: turn.execution_id ? 'SAVED_FORECAST_REPHRASE' : 'EDITORIAL_CONNECTIVE',
    initial_sha256: initial.content_sha256, initial_saved_at: initial.saved_at,
    initial_execution_id: turn.execution_id ?? null,
  };
  if (withSourceIds) {
    const panelIds = initial.records.map(record => record.execution_id);
    if (!panelIds.length || panelIds.some(id => typeof id !== 'string' || !id.trim()) ||
        new Set(panelIds).size !== panelIds.length) {
      throw new Error('roundtable initial execution IDs missing or duplicated');
    }
    // Questions and transitions are editorial assembly of the saved panel.
    // Cite that context without inventing a model execution for their speaker.
    basis.source_scope = turn.execution_id ? 'SPEAKER_FORECAST' : 'INITIAL_PANEL_CONTEXT';
    basis.source_initial_execution_ids = turn.execution_id ? [turn.execution_id] : panelIds;
  }
  return basis;
}

export function buildRoundtable({ initial, comparison, roster, now, extraTopics, characterSourceAccess }) {
  const openedAt = now();
  const registry = characterRegistry(roster, characterSourceAccess);
  const editor = registry.participants.find(person => person.id === EDITOR);
  const reporter = registry.participants.find(person => person.id === REPORTER);
  const people = new Map(registry.participants.map(person => [person.id, person]));
  const records = new Map(initial.records.map(record => [record.forecaster_id, record]));
  const paper = records.get('HONSHI');
  const course = comparison.topics.find(topic => topic.id === 'COURSE').course;
  const unframed = initial.schema === 'prism.forecast_declarations/v1';
  const field = [...initial.runners];
  if (!unframed) field.sort((a, b) => a.horse_no - b.horse_no);
  const horses = new Map(field.map(horse => [runnerKey(horse), horse]));
  const topics = comparison.topics.map(topic => ({ id: topic.id, title: topic.title, turns: [] }));
  const [all, shape, info, cases, bets] = topics.map(topic => topic.turns);
  const speak = (turns, record, text, extra = {}) =>
    statement(turns, people.get(record.forecaster_id), text, { ...extra, record });

  const locality = [SURFACES[course.surface], `${course.distance_m}m`, DIRECTIONS[course.direction]].filter(Boolean).join('・');
  const order = unframed ? '出馬表の掲載順に見ていきましょう。' : '枠順の内から見ていきましょう。';
  statement(all, editor, `${initial.race_name}は${locality}、${field.length}頭です。${order}`);
  const questions = [
    name => `${name}は、今回の条件でどこを評価しましたか？`,
    name => `${name}の過去走から、どんな点が気になりますか？`,
    name => `${name}を印の候補に入れる根拠はありますか？`,
    name => `${name}の評価を決めた材料を聞かせてください。`,
  ];
  const voiceUses = new Map();
  for (const [index, horse] of field.entries()) {
    const identity = runnerKey(horse);
    const voice = selectVoice(initial.records, horse, paper, voiceUses);
    voiceUses.set(voice.forecaster_id, (voiceUses.get(voice.forecaster_id) ?? 0) + 1);
    const judgement = diagnosis(voice, identity);
    const label = horse.frame_no ? `${horse.frame_no}枠${describeHorse(horse)}` : describeHorse(horse);
    const question = statement(all, reporter, questions[index % questions.length](label), { horse });
    const reply = speak(all, voice, readerReason(judgement.reason), { horse, reply: question });
    const overall = diagnosis(paper, identity);
    if (voice !== paper && judgement.score !== null && !overall.mark &&
        voice.picks.some(pick => runnerKey(pick) === identity)) {
      speak(all, paper, `本紙の一次印では無印です。${readerReason(overall.reason)}`, { horse, reply });
    }
  }

  statement(shape, editor, course.surface === 'BANEI'
    ? 'ばんえいは直線の障害と馬場水分を見ます。水分が多いと馬場は軽くなりやすいので、水分の発表が判断材料になります。'
    : '続いてコースと展開です。同じ距離の実績と、今回の馬場の傾向は分けて見ましょう。');
  if (comparison.track_condition) {
    statement(shape, reporter, course.surface === 'BANEI'
      ? `出馬表の馬場水分は${comparison.track_condition}％です。この数字を判断材料に入れましょう。`
      : `取得時点の公式馬場は${comparison.track_condition}です。`);
  }
  for (const finding of comparison.topics.find(topic => topic.id === 'COURSE').findings) {
    const record = records.get(finding.forecaster_id);
    const horse = horses.get(runnerKey(finding.top_pick));
    const question = statement(shape, reporter, `${record.specialty}から見ると、今回はどうでしょうか？`, { horse });
    speak(shape, record, horse ? `${describeHorse(horse)}を上位に見ました。${readerReason(finding.reason)}` : readerReason(finding.reason),
      { horse, reply: question });
  }

  statement(info, editor, '近走の数字だけでは分からない材料も確認します。状態、調教、騎手や陣営の情報を聞きましょう。');
  for (const finding of comparison.topics.find(topic => topic.id === 'INFORMATION').findings) {
    const record = records.get(finding.forecaster_id);
    const horse = horses.get(runnerKey(finding.top_pick));
    speak(info, record, horse ? `${describeHorse(horse)}を評価しました。${readerReason(finding.reason)}` : readerReason(finding.reason), { horse });
  }
  const informationQuestion = statement(info, reporter, '見送りの担当がいる点は、馬を低く評価したと受け取っていいですか？');
  statement(info, editor, '資料不足と評価の低さは別です。確認できた根拠を使い、未取得の資料は判断の保留として扱います。',
    { reply: informationQuestion });

  statement(cases, editor, '本命の根拠を比べましょう。別の馬を推す意見からも、各候補の弱点を確かめます。');
  const nominations = comparison.topics.find(topic => topic.id === 'CASE').nominations;
  const advocates = new Map(nominations.map(row => [runnerKey(row), initial.records.find(record =>
    record.forecaster_id !== REPORTER && runnerKey(record.picks[0]) === runnerKey(row))]));
  const presentations = new Map();
  for (const record of initial.records.filter(row => row.forecaster_id !== REPORTER && row.picks.length)) {
    const identity = runnerKey(record.picks[0]);
    const horse = horses.get(identity);
    const presentation = speak(cases, record, `◎は${describeHorse(horse)}です。${readerReason(diagnosis(record, identity).reason)}`, { horse });
    if (advocates.get(identity) === record) presentations.set(identity, presentation);
  }
  if (!presentations.size) {
    const question = statement(cases, reporter, '本命候補がまとまらなかった理由を教えてください。');
    statement(cases, editor, '比較に使える材料が限られています。各担当の見送り理由を確認しましょう。', { reply: question });
  }
  for (const [identity, presentation] of presentations) {
    const record = advocates.get(identity);
    const horse = horses.get(identity);
    const rival = [...advocates.values()].find(other => other && runnerKey(other.picks[0]) !== identity);
    const rivalKey = runnerKey(rival?.picks[0]);
    const rivalHorse = horses.get(rivalKey);
    const rivalAssessment = rival && diagnosis(rival, identity);
    const condition = readerReason(diagnosis(record, identity).reason);
    const rivalReason = rival && readerReason(diagnosis(rival, rivalKey).reason);
    const challenge = Number.isFinite(rivalAssessment?.score)
      ? `${describeHorse(horse)}について、こちらの担当で見たのは次の点です。${readerReason(rivalAssessment.reason)} ${describeHorse(rivalHorse)}にも根拠があります。${rivalReason}`
      : rival && `${describeHorse(horse)}は、こちらの担当では比較材料が足りません。評価できた${describeHorse(rivalHorse)}を推します。${rivalReason}`;
    const reply = rival
      ? speak(cases, rival, challenge, { horse: rivalHorse, reply: presentation, kind: 'REBUTTAL' })
      : statement(cases, reporter, `${describeHorse(horse)}を評価したうえで、どこを確認したいですか？`, { horse, reply: presentation });
    speak(cases, record, rival
      ? `その点も比較に残しましょう。そのうえで${describeHorse(horse)}を推す材料はここです。${condition}`
      : `現在の根拠は${condition} 当日の状態や馬場に変化があれば見直します。`, { horse, reply, kind: 'RESPONSE' });
  }

  const chosenExtras = extraTopics ?? comparison.extra_topics ??
    (/ジャパンカップ|有馬記念|東京優駿|日本ダービー/.test(initial.race_name) ? ['PEDIGREE', 'RIDER', 'RISK'] : []);
  if (!Array.isArray(chosenExtras) || new Set(chosenExtras).size !== chosenExtras.length ||
      chosenExtras.some(id => !Object.hasOwn(EXTRA_TOPICS, id))) throw new Error('unsupported or duplicate additional roundtable topics');
  const appendedTopics = chosenExtras.map(id => {
    const specification = EXTRA_TOPICS[id];
    const turns = [];
    statement(turns, editor, specification.title + 'を別の角度から確かめます。');
    const question = statement(turns, reporter, specification.question);
    for (const method of specification.methods) {
      const record = initial.records.find(row => row.execution.method === method);
      if (!record) continue;
      const horse = horses.get(runnerKey(record.picks[0]));
      const reason = horse ? diagnosis(record, runnerKey(horse)).reason : record.skip_reason;
      speak(turns, record, horse ? `${describeHorse(horse)}を候補に残しました。${readerReason(reason)}`
        : `判断を保留します。${reason}`, { horse, reply: question });
    }
    statement(turns, editor, specification.closing);
    return { id, title: specification.title, turns };
  });
  topics.splice(topics.length - 1, 0, ...appendedTopics);

  statement(bets, editor, unframed
    ? '候補を馬名で確認します。仮想買い目は枠順と馬番の公表後に決めましょう。'
    : '一次段階の買い目を確認します。一点100円の仮想買い目です。');
  for (const record of initial.records.filter(row => row.forecaster_id !== REPORTER)) {
    const horse = horses.get(runnerKey(record.picks[0]));
    const decision = record.tickets.length ? ticketText(record.tickets, horses) + '。'
      : unframed && horse ? `候補は${describeHorse(horse)}です。${record.skip_reason}` : `見送ります。${record.skip_reason}`;
    speak(bets, record, decision, { horse });
  }
  const rio = records.get(REPORTER);
  const rioKey = runnerKey(rio.picks[0]);
  const rioHorse = horses.get(rioKey);
  if (rioHorse) {
    speak(bets, rio, `一次予想は◎${describeHorse(rioHorse)}です。${readerReason(diagnosis(rio, rioKey).reason)} ${rio.tickets.length ? ticketText(rio.tickets, horses) + '。' : rio.skip_reason}`, { horse: rioHorse });
  } else {
    speak(bets, rio, `一次予想は見送りです。${rio.skip_reason}`);
  }
  statement(bets, editor, '意見が分かれた馬も候補に残し、各担当に最終判断を戻します。');
  for (const topic of topics) for (const turn of topic.turns) {
    turn.evidence_basis = evidenceBasis(initial, turn, true);
  }
  return {
    schema: 'prism.roundtable/v1', race_id: initial.race_id, initial_sha256: initial.content_sha256,
    mode: 'local_evidence_dialogue', facilitator_id: EDITOR, opened_at: openedAt, recorded_at: now(),
    generation: { method: 'EVIDENCE_PROGRAM_ASSEMBLY', independent_model_utterances: false,
      character_provenance_schema: PROVENANCE_SCHEMA,
      evidence_provenance_schema: EVIDENCE_PROVENANCE_SCHEMA,
      description: '担当別に保存された予想を根拠として組み立てた編集会議。モデル同士の実発言ではない。' },
    character_registry: registry,
    topics,
  };
}

export function validateRoundtable(roundtable, initial, roster) {
  if (roundtable?.schema !== 'prism.roundtable/v1' || roundtable.race_id !== initial.race_id ||
      roundtable.initial_sha256 !== initial.content_sha256 || roundtable.facilitator_id !== roster.facilitator.id ||
      roundtable.mode !== 'local_evidence_dialogue' ||
      !(Date.parse(initial.saved_at) <= Date.parse(roundtable.opened_at)) ||
      !(Date.parse(roundtable.opened_at) <= Date.parse(roundtable.recorded_at)) ||
      !(Date.parse(roundtable.recorded_at) < Date.parse(initial.off_at)) ||
      !Array.isArray(roundtable.topics) ||
      roundtable.topics[0]?.id !== 'DIAGNOSIS' || roundtable.topics.at(-1)?.id !== 'BETS' ||
      roundtable.topics.filter(topic => CORE_TOPICS.includes(topic.id)).map(topic => topic.id).join(',') !== CORE_TOPICS.join(',') ||
      new Set(roundtable.topics.map(topic => topic.id)).size !== roundtable.topics.length ||
      roundtable.topics.some(topic => !CORE_TOPICS.includes(topic.id) && !Object.hasOwn(EXTRA_TOPICS, topic.id))) {
    throw new Error('roundtable identity, time, or five-topic coverage mismatch');
  }
  const people = new Map([[roster.facilitator.id, roster.facilitator],
    ...initial.records.map(record => [record.forecaster_id, { name: record.display_name }])]);
  const forecastIds = new Map(initial.records.map(record => [record.forecaster_id, record.execution_id]));
  const identities = new Set(initial.runners.map(runnerKey));
  const diagnosed = new Set();
  const betVoices = new Set();
  if (![roundtable.opened_at, roundtable.recorded_at].every(offsetTime)) {
    throw new Error('roundtable requires timezone-aware timestamps');
  }
  if (roundtable.generation && (roundtable.generation.method !== 'EVIDENCE_PROGRAM_ASSEMBLY' ||
      roundtable.generation.independent_model_utterances !== false)) {
    throw new Error('program-assembled roundtable must not claim independent model utterances');
  }
  // Historical originals have no provenance extension. Read them without
  // rewriting them; any object carrying the extension must carry it completely.
  const hasProvenance = roundtable.generation?.character_provenance_schema !== undefined ||
    roundtable.character_registry?.schema !== undefined ||
    roundtable.topics.some(topic => topic.turns?.some(turn => turn.character_provenance !== undefined || turn.evidence_basis !== undefined));
  const hasSourceIds = roundtable.generation?.evidence_provenance_schema !== undefined ||
    roundtable.topics.some(topic => topic.turns?.some(turn =>
      turn.evidence_basis?.source_scope !== undefined || turn.evidence_basis?.source_initial_execution_ids !== undefined));
  if (hasSourceIds && roundtable.generation?.evidence_provenance_schema !== EVIDENCE_PROVENANCE_SCHEMA) {
    throw new Error('roundtable evidence provenance schema mismatch');
  }
  if (hasSourceIds && !hasProvenance) {
    throw new Error('roundtable evidence provenance requires complete character and turn provenance');
  }
  let canonicalPeople;
  if (hasProvenance) {
    const registry = characterRegistry(roster, roundtable.character_registry?.source_access);
    if (roundtable.generation?.character_provenance_schema !== PROVENANCE_SCHEMA ||
        !isDeepStrictEqual(roundtable.character_registry, registry)) {
      throw new Error('roundtable character registry does not match its canonical cached sources');
    }
    canonicalPeople = new Map(registry.participants.map(person => [person.id, person]));
  }
  for (const topic of roundtable.topics) {
    if (topic.turns?.[0]?.speaker_id !== EDITOR || topic.turns.length < 3) {
      throw new Error(`roundtable topic has no facilitated exchange: ${topic.id}`);
    }
    const prior = new Map();
    for (const turn of topic.turns) {
      const person = people.get(turn.speaker_id);
      const response = turn.responds_to === undefined ? null : prior.get(turn.responds_to);
      const subject = runnerKey(turn);
      if (hasProvenance && (turn.character_id !== turn.speaker_id || turn.generation_mode !== 'PROGRAM_ASSEMBLED' ||
          !isDeepStrictEqual(turn.character_provenance, canonicalPeople.get(turn.speaker_id)?.character_provenance) ||
          !isDeepStrictEqual(turn.evidence_basis, evidenceBasis(initial, turn, hasSourceIds)))) {
        throw new Error(`roundtable turn lacks matching character or evidence provenance: ${topic.id}/${turn.turn_id}`);
      }
      if (!person || person.name !== turn.name || typeof turn.text !== 'string' || !turn.text.trim() ||
          turn.turn_id !== prior.size + 1 ||
          (turn.execution_id !== undefined && forecastIds.get(turn.speaker_id) !== turn.execution_id) ||
          (subject !== undefined && !identities.has(subject)) ||
          (turn.responds_to !== undefined && (!response || response.speaker_id === turn.speaker_id))) {
        throw new Error(`invalid roundtable turn: ${topic.id}/${turn.turn_id}`);
      }
      if (topic.id === 'DIAGNOSIS' && response?.speaker_id === REPORTER && turn.execution_id &&
          subject !== undefined && runnerKey(response) === subject) diagnosed.add(subject);
      if (topic.id === 'BETS' && turn.execution_id) betVoices.add(turn.speaker_id);
      if ((turn.kind === 'REBUTTAL' && (topic.id !== 'CASE' || !response || !turn.execution_id ||
          !subject || !runnerKey(response) || subject === runnerKey(response))) ||
          (turn.kind === 'RESPONSE' && (topic.id !== 'CASE' || !response || !turn.execution_id))) {
        throw new Error('roundtable rebuttal or reply does not match its subject');
      }
      prior.set(turn.turn_id, turn);
    }
  }
  if (diagnosed.size !== identities.size || betVoices.size !== initial.records.length) {
    throw new Error('roundtable lacks full-field diagnosis or forecaster ticket coverage');
  }
  return roundtable;
}

export function compareFinalForecasts(initial, finalRecords) {
  return finalRecords.map(record => {
    const prior = initial.records.find(row => row.forecaster_id === record.forecaster_id);
    return {
      forecaster_id: record.forecaster_id, name: record.display_name,
      initial_execution_id: prior.execution_id, final_execution_id: record.execution_id,
      initial_pick: prior.picks[0] ?? null, final_pick: record.picks[0] ?? null,
      changed: JSON.stringify(prior.picks) !== JSON.stringify(record.picks) ||
        JSON.stringify(prior.tickets) !== JSON.stringify(record.tickets),
      reason: record.review_reason ?? record.skip_reason,
    };
  });
}

export function formatRoundtable(roundtable, raceName = roundtable.race_id) {
  const lines = [`# 座談会｜${raceName}`, '',
    '担当別の一次予想をもとに、質問・反論・回答を組み立てた自動編集版です。', ''];
  for (const topic of roundtable.topics) {
    lines.push(`## ${topic.title}`, '');
    for (const turn of topic.turns) lines.push(`**${turn.name}**「${turn.text}」`, '');
  }
  return lines.join('\n') + '\n';
}

export function formatForecastChanges(changes) {
  const horse = pick => pick ? `${pick.mark}${describeHorse(pick)}` : '見送り';
  const lines = ['## 座談会後の最終判断', '', '| 担当 | 一次 | 最終 | 判断の理由 |', '|---|---|---|---|'];
  for (const row of changes) {
    const reason = (row.reason ?? '担当の評価を維持。').replaceAll('|', '｜').replaceAll('\n', ' ');
    lines.push(`| ${row.name} | ${horse(row.initial_pick)} | ${horse(row.final_pick)} | ${reason} |`);
  }
  return lines.join('\n') + '\n';
}
