"""Write exact Node-validated newspaper UTF-8 bytes with the shared policy.

This stdlib-only bridge performs no forecast, render, or directory creation.
Exit 0 binds a saved file to its bytes/SHA; exit 1 is a typed capacity deferral;
ordinary input/config/filesystem errors remain stderr/exit 2.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from prism_paper.storage import PaperStorageAdmissionError, write_paper_json_bytes
from storage_policy import load_storage_policy


SCHEMA = 'prism.newspaper_input_write/v1'
BYTE_FIELDS = ('payload_bytes', 'free_bytes', 'reserve_bytes', 'required_free_bytes',
               'block_rounded_estimate_bytes', 'estimated_block_bytes', 'metadata_allowance_bytes')


def _budget(decision):
    # JavaScript consumers verify these exact decimals with BigInt. Retain the
    # shared numeric decision as-is; do not narrow the common config's integers.
    return {key: str(decision[key]) for key in BYTE_FIELDS}


def write_input(path, data, race_id, explicit_config=None):
    """Validate envelope identity, then save these bytes without reserialization."""
    if not isinstance(data, bytes):
        raise TypeError('serialized UTF-8 JSON bytes required')
    value = json.loads(data.decode('utf-8'))
    if (not re.fullmatch(r'\d{8}-(?:JRA|NAR)-[A-Z]+-\d{2}', race_id)
            or not isinstance(value, dict) or value.get('schema') != 'prism.newspaper_inputs/v1'
            or value.get('race_id') != race_id):
        raise ValueError('newspaper input envelope identity mismatch')
    path = Path(path).absolute()
    identity = {'schema': SCHEMA, 'race_id': race_id, 'output_path': str(path),
                'payload_bytes': len(data), 'payload_sha256': sha256(data).hexdigest()}
    policy = load_storage_policy(explicit_config)
    try:
        decision = write_paper_json_bytes(path, data, reserve_bytes=policy['reserve_bytes'], replace=False)
    except PaperStorageAdmissionError as error:
        return {**identity, 'status': 'INCOMPLETE', 'json_saved': False,
                'dependent_work_started': False, 'paper_deferred': [error.decision],
                'budget_decimal_bytes': _budget(error.decision)}, 1
    return {**identity, 'status': 'SAVED', 'json_saved': True,
            'paper_storage_admission': decision, 'budget_decimal_bytes': _budget(decision)}, 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--race', required=True)
    parser.add_argument('--config', type=Path)
    args = parser.parse_args(argv)
    try:
        receipt, status = write_input(args.out, sys.stdin.buffer.read(), args.race, args.config)
    except (OSError, ValueError, TypeError) as error:
        print(f'{type(error).__name__}: {error}', file=sys.stderr)
        return 2
    print(json.dumps(receipt, ensure_ascii=False))
    return status


if __name__ == '__main__':
    raise SystemExit(main())
