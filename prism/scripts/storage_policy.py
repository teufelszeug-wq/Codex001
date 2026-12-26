"""Admission estimates for new forecast writes; never a global runtime gate.

All sizes are decimal bytes.  A free-space probe does not reserve space and
cannot guarantee a later write; unexpected ENOSPC must still preserve partials.
"""
from datetime import datetime, timezone
from pathlib import Path
import shutil
import sys

if __name__ == '__main__':
    # The read-only CLI must not create helper bytecode even when invoked
    # without -B or a PYTHONDONTWRITEBYTECODE environment setting.
    sys.dont_write_bytecode = True

from operations_runtime import config_path, load_config


DEFAULT_STORAGE_POLICY = {'reserve_bytes': 20_000_000, 'new_forecast_bytes': 20_000_000}


def load_storage_policy(explicit_config=None, environ=None):
    """Use the runtime's explicit > environment > standard config precedence.

    The optional standard file may be absent (standalone tools use defaults).
    A selected explicit/environment file must exist.  Only the two documented
    storage_policy keys are accepted; values must be nonnegative integers.
    """
    import os
    env = os.environ if environ is None else environ
    selected = config_path(explicit_config, env)
    explicit = bool(explicit_config or env.get('PRISM_OPERATIONS_CONFIG'))
    if not selected.exists() and not explicit:
        return {**DEFAULT_STORAGE_POLICY, 'config_path': None, 'policy_source': 'defaults'}
    config = load_config(selected)
    supplied = config.get('storage_policy', {})
    if not isinstance(supplied, dict):
        raise ValueError('storage_policy must be an object')
    unknown = set(supplied) - set(DEFAULT_STORAGE_POLICY)
    if unknown:
        raise ValueError('unknown storage_policy keys: ' + ', '.join(sorted(unknown)))
    if any(type(value) is not int or value < 0 for value in supplied.values()):
        raise ValueError('storage_policy values must be nonnegative integer decimal bytes')
    return {**DEFAULT_STORAGE_POLICY, **supplied, 'config_path': str(selected),
            'policy_source': 'operations_config'}


def assess_forecast_storage(directory, *, stage, explicit_config=None, environ=None):
    policy = load_storage_policy(explicit_config, environ)
    probe = Path(directory).expanduser().absolute()
    # A denied admission must not create a new history/race directory merely
    # to discover its filesystem.  Walk to the closest existing directory.
    while not probe.is_dir():
        if probe.parent == probe:
            raise ValueError('no existing directory for storage probe')
        probe = probe.parent
    free = shutil.disk_usage(probe).free
    required = policy['reserve_bytes'] + policy['new_forecast_bytes']
    return {'status': 'ADMITTED' if free >= required else 'DEFERRED_INSUFFICIENT_STORAGE',
            'admitted': free >= required, 'stage': stage,
            'observed_at': datetime.now(timezone.utc).isoformat(), 'probe_directory': str(probe),
            'free_bytes': free, 'required_free_bytes': required,
            'reserve_bytes': policy['reserve_bytes'], 'new_forecast_bytes': policy['new_forecast_bytes'],
            'bytes_unit': 'decimal_bytes', 'estimate_only': True, 'space_reserved': False,
            'config_path': policy['config_path'], 'policy_source': policy['policy_source']}


def assess_settlement_storage(directory, *, reserve_bytes, max_source_bytes):
    """Estimate result-source writes before a settlement fetch, without writing.

    The caller supplies the shared reserve selected for this operation. Allow
    one bounded raw response and its portable copy, plus1M for JSON/temporaries;
    feedback database insertion retains its separate payload-aware admission.
    """
    if type(reserve_bytes) is not int or reserve_bytes < 0:
        raise ValueError('settlement reserve must be a nonnegative integer decimal byte count')
    if type(max_source_bytes) is not int or max_source_bytes <= 0:
        raise ValueError('settlement source limit must be a positive integer decimal byte count')
    probe = Path(directory).expanduser().absolute()
    while not probe.is_dir():
        if probe.parent == probe:
            raise ValueError('no existing directory for settlement storage probe')
        probe = probe.parent
    free = shutil.disk_usage(probe).free
    raw_copy_allowance = 2 * max_source_bytes
    overhead_allowance = 1_000_000
    estimated_write = raw_copy_allowance + overhead_allowance
    required = reserve_bytes + estimated_write
    return {'schema': 'prism.settlement_storage_admission/v1', 'stage': 'settlement_prepare',
            'status': 'ADMITTED' if free >= required else 'DEFERRED_INSUFFICIENT_STORAGE',
            'admitted': free >= required, 'observed_at': datetime.now(timezone.utc).isoformat(),
            'probe_directory': str(probe), 'free_bytes': free, 'required_free_bytes': required,
            'reserve_bytes': reserve_bytes, 'max_source_bytes': max_source_bytes,
            'raw_copy_allowance_bytes': raw_copy_allowance, 'overhead_allowance_bytes': overhead_allowance,
            'estimated_write_bytes': estimated_write, 'bytes_unit': 'decimal_bytes',
            'estimate_only': True, 'space_reserved': False, 'success_guaranteed': False}


class StorageAdmissionError(ValueError):
    def __init__(self, decision):
        self.decision = decision
        super().__init__('new forecast deferred: '
                         f"{decision['free_bytes']} free bytes < {decision['required_free_bytes']} "
                         'estimated forecast plus reserve bytes')


def require_forecast_storage(directory, *, stage, explicit_config=None, environ=None):
    decision = assess_forecast_storage(directory, stage=stage,
                                       explicit_config=explicit_config, environ=environ)
    if not decision['admitted']:
        raise StorageAdmissionError(decision)
    return decision


def main(argv=None):
    """Expose only the shared read-only policy, without probing or writing."""
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stdout-policy', action='store_true', required=True)
    parser.add_argument('--config', type=Path)
    args = parser.parse_args(argv)
    try:
        policy = load_storage_policy(args.config)
    except (OSError, ValueError, TypeError) as error:
        print(f'{type(error).__name__}: {error}', file=sys.stderr)
        return 2
    print(json.dumps({'schema': 'prism.storage_policy/v1', **policy}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
