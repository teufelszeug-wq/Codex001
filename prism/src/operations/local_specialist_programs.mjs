import * as legacy from './local_specialist_programs_v1_0_0.mjs';
import * as numbered from './local_specialist_programs_v1_0_1.mjs';
import * as declarations from './local_specialist_declarations_v1_0_2.mjs';

// Archived modules retain the exact original source bytes: implementation hashes
// and replay inputs of saved numbered forecasts must never change with dispatch.
const versions = { '1.0.0': legacy, '1.0.1': numbered, '1.0.2': declarations };
const equal = (left, right) => JSON.stringify(left) === JSON.stringify(right);

export const getLocalProgram = numbered.getLocalProgram;
export const listLocalPrograms = numbered.listLocalPrograms;
export const LOCAL_PROGRAMS_SHA256 = numbered.LOCAL_PROGRAMS_SHA256;
export const LOCAL_DECLARATION_PROGRAMS_SHA256 = declarations.LOCAL_PROGRAMS_SHA256;

export function localProgramsSha256(card) {
  return card?.entry_stage === 'DECLARATIONS' ? LOCAL_DECLARATION_PROGRAMS_SHA256 : LOCAL_PROGRAMS_SHA256;
}

export function getLocalProgramVersion(method, version, implementation) {
  const module = versions[version];
  if (!module) throw new Error('UNKNOWN_LOCAL_PROGRAM_VERSION:' + version);
  const descriptor = module.getLocalProgram(method);
  if (implementation !== undefined && descriptor.implementation_sha256 !== implementation) {
    throw new Error('UNKNOWN_LOCAL_PROGRAM_IMPLEMENTATION:' + implementation);
  }
  return descriptor;
}

export function replayLocalProgram({ programVersion, implementationSha256, ...args }) {
  getLocalProgramVersion(args.agent.method, programVersion, implementationSha256);
  return versions[programVersion].executeLocalProgram(args);
}

export function versionedLocalProgramInput(method, version, card, evidence = []) {
  getLocalProgramVersion(method, version);
  return versions[version].localProgramInput(method, card, evidence);
}

export function localProgramInput(method, card, evidence = []) {
  return (card?.entry_stage === 'DECLARATIONS' ? declarations : numbered).localProgramInput(method, card, evidence);
}

export function executeLocalProgram(args) {
  return (args.card?.entry_stage === 'DECLARATIONS' || args.phase === 'DECLARATIONS'
    ? declarations : numbered).executeLocalProgram(args);
}

export function verifyLocalProgramTrace(record) {
  const run = record?.execution;
  if (record?.mode !== 'independent_specialist_program' || record?.independent_execution !== true || run?.provider !== 'local_program') return false;
  try {
    const expected = getLocalProgramVersion(run.method, run.program_version, run.implementation_sha256);
    return run.program_id === expected.program_id && /^[a-f0-9]{64}$/.test(run.input_sha256) &&
      run.validation?.level === expected.validation.level && run.validation?.predictive_performance === 'UNVALIDATED' &&
      (run.program_version !== '1.0.2' || equal(run.supported_phases, expected.supported_phases) &&
        equal(run.identity_adapter, expected.identity_adapter));
  } catch { return false; }
}

export const verifyLocalProgramExecution = verifyLocalProgramTrace;
