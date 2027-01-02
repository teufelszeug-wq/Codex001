"""Save exact Node-validated Markdown bytes through shared immutable admission.

This stdlib-only bridge does not validate meetings, create directories or render
papers. Exit0 confirms saved bytes; exit1 is a typed capacity deferral;
ordinary argument/input/config/filesystem errors use stderr and exit2.
"""
import argparse
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'src'), str(Path(__file__).resolve().parent)]
from prism_paper.storage import PaperStorageAdmissionError, write_paper_text_bytes
from storage_policy import load_storage_policy

SCHEMA = 'prism.roundtable_article_write/v1'
BYTE_FIELDS = ('payload_bytes', 'free_bytes', 'reserve_bytes', 'required_free_bytes',
               'block_rounded_estimate_bytes', 'estimated_block_bytes', 'metadata_allowance_bytes')


def output_path(path):
    if isinstance(path, str) and not path:
        raise ValueError('article output path must be nonempty')
    path = Path(path).absolute()
    if os.path.lexists(path):
        raise FileExistsError(errno.EEXIST, 'immutable article output already exists', str(path))
    if not path.parent.is_dir():
        raise ValueError('article output parent must already be a directory')
    return path


def write_article(path, data, race_id, explicit_config=None):
    path = output_path(path)
    if not isinstance(data, bytes) or not data or not data.decode('utf-8').strip():
        raise ValueError('nonempty UTF-8 article bytes required')
    if not isinstance(race_id, str) or not re.fullmatch(r'\d{8}-(?:JRA|NAR)-[A-Z]+-\d{2}', race_id):
        raise ValueError('invalid article race identity')
    identity = {'schema': SCHEMA, 'race_id': race_id, 'output_path': str(path),
                'payload_bytes': len(data), 'payload_sha256': sha256(data).hexdigest()}
    policy = load_storage_policy(explicit_config)
    try:
        decision = write_paper_text_bytes(path, data, reserve_bytes=policy['reserve_bytes'])
    except PaperStorageAdmissionError as error:
        return {**identity, 'status': 'INCOMPLETE', 'text_saved': False,
                'dependent_work_started': False, 'paper_deferred': [error.decision],
                'budget_decimal_bytes': {key: str(error.decision[key]) for key in BYTE_FIELDS}}, 1
    if (not isinstance(decision, dict) or decision.get('text_saved') is not True or
            decision.get('mutable_target_replace') is not False or path.read_bytes() != data):
        raise ValueError('article output save was not verified')
    return {**identity, 'status': 'SAVED', 'text_saved': True,
            'paper_storage_admission': decision,
            'budget_decimal_bytes': {key: str(decision[key]) for key in BYTE_FIELDS}}, 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True)
    parser.add_argument('--race', required=True)
    parser.add_argument('--config', type=Path)
    args = parser.parse_args(argv)
    try:
        path = output_path(args.out)
        receipt, status = write_article(path, sys.stdin.buffer.read(), args.race, args.config)
    except (OSError, ValueError, TypeError) as error:
        print(f'{type(error).__name__}: {error}', file=sys.stderr)
        return 2
    print(json.dumps(receipt, ensure_ascii=False))
    return status


if __name__ == '__main__':
    raise SystemExit(main())
