"""Create a private, held-out-race research paper; never uploads raw records.

The research JSON/HTML pair is immutable. Capacity is admitted for both full
UTF-8 temporaries before mkdir; ENOSPC retains partial files and uses exit1.
Ordinary input/configuration/filesystem errors use stderr and exit2.
"""
import argparse
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import sys

sys.dont_write_bytecode = True
sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'src'),
                str(Path(__file__).resolve().parent)]
from prism_validation.feature_replay import load_observations, build_rows, research_paper_dto
from prism_paper import render_research_paper
from prism_paper.storage import (PaperStorageAdmissionError, _write_paper_bytes,
    paper_write_full, require_research_storage)
from storage_policy import load_storage_policy

OUTPUT_NAMES = ('research_race.json', 'PRISM_JANUARY_RESEARCH.html')
PUBLIC_REPOSITORY = Path(__file__).resolve().parents[2]
STAGE = 'research_paper_artifact_write'


def output_path(value):
    """Reject known originals and bad raw ancestors before input/config reads."""
    if isinstance(value, str) and not value:
        raise ValueError('research paper output path must be nonempty')
    raw = Path(value).expanduser().absolute()
    for ancestor in (raw, *raw.parents):
        if os.path.lexists(ancestor) and not ancestor.is_dir():
            raise ValueError('research output or ancestor is not a directory')
    for name in OUTPUT_NAMES:
        path = raw / name
        if os.path.lexists(path):
            raise FileExistsError(errno.EEXIST, 'immutable research output already exists', str(path))
    target = raw.resolve()
    if target == PUBLIC_REPOSITORY or PUBLIC_REPOSITORY in target.parents:
        raise ValueError('actual-race paper output must be outside public repository')
    return target


def write_research_artifacts(target, dto, html, explicit_config=None):
    """Persist one validated research pair, without replacing either file."""
    target = output_path(target)
    if not isinstance(html, str):
        raise TypeError('research HTML text required')
    artifacts = ((OUTPUT_NAMES[0], (json.dumps(dto, ensure_ascii=False, indent=2) + '\n').encode('utf-8')),
                 (OUTPUT_NAMES[1], html.encode('utf-8')))
    policy = load_storage_policy(explicit_config)
    completed = []
    decision = None
    try:
        decision = require_research_storage(target, [len(data) for _, data in artifacts],
                                            reserve_bytes=policy['reserve_bytes'])
        target.mkdir(parents=True, exist_ok=True)
        # Recheck both named paths before the first temporary. Exclusive links
        # also protect originals created between this check and either commit.
        if output_path(target) != target:
            raise ValueError('research output location changed')
        for name, data in artifacts:
            path = target / name
            _write_paper_bytes(path, data, reserve_bytes=policy['reserve_bytes'], replace=False,
                admit=lambda *args, **kwargs: decision, stage=STAGE,
                label='research artifact', saved_field='artifact_saved')
            completed.append(path)
            if path.is_symlink() or not path.is_file() or path.read_bytes() != data:
                raise ValueError('research artifact readback mismatch')
        # Verify the pair again after the final commit; a later write must not
        # turn an earlier artifact's changed bytes into pair-level success.
        for name, data in artifacts:
            path = target / name
            if path.is_symlink() or not path.is_file() or path.read_bytes() != data:
                raise ValueError('research pair readback mismatch')
    except OSError as error:
        deferred = paper_write_full(target, error, stage=STAGE, decision=decision,
                                    completed_files=completed)
        raise deferred from error
    except PaperStorageAdmissionError as error:
        prior = [str(path) for path in completed]
        error.decision['completed_new_files'] = list(dict.fromkeys(
            prior + error.decision.get('completed_new_files', [])))
        raise
    return {'status': 'SAVED', 'artifacts_saved': True,
            'paper_storage_admission': decision,
            'artifacts': [{'path': str(target / name), 'bytes': len(data),
                           'sha256': sha256(data).hexdigest()} for name, data in artifacts]}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('january', 'bootstrap', 'database', 'report', 'models', 'out'):
        p.add_argument('--' + name, required=True)
    p.add_argument('--race-id')
    p.add_argument('--config', type=Path)
    a = p.parse_args(argv)
    try:
        target = output_path(a.out)
        january = json.loads(Path(a.january).read_text())
        report = json.loads(Path(a.report).read_text())
        rows = build_rows(january, json.loads(Path(a.bootstrap).read_text()), load_observations(a.database))
        row = next(r for r in rows if report['holdout_dates'][0] <= r['date'] <= report['holdout_dates'][1]
                   and (not a.race_id or r['race_id'] == a.race_id))
        race = next(r for r in january if r['race_id'] == row['race_id'])
        models = json.loads(Path(a.models).read_text())
        dto = research_paper_dto(race, row, models['plus_both'], a.database)
        html = render_research_paper(dto, report)
        saved = write_research_artifacts(target, dto, html, a.config)
        if saved.get('artifacts_saved') is not True:
            raise ValueError('research pair save was not verified')
    except PaperStorageAdmissionError as error:
        print(json.dumps({'schema': 'prism.research_paper_write/v1', 'status': 'INCOMPLETE',
                          'artifacts_saved': False, 'paper_deferred': [error.decision],
                          'artifact_writes_started': bool(error.decision.get('temporary_path')
                              or error.decision.get('completed_new_files')),
                          'dependent_work_allowed': False}, ensure_ascii=False))
        return 1
    except (OSError, ValueError, TypeError, KeyError, StopIteration, sqlite3.Error) as error:
        print(f'{type(error).__name__}: {error}', file=sys.stderr)
        return 2
    print(json.dumps({'race_id': dto['race_id'], 'runners': len(dto['runners']),
                      'pages': 4, 'html': str(target / OUTPUT_NAMES[1])}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
