"""Synthetic RAM-only publication admission, artifact and restart checks."""
from datetime import datetime, timedelta, timezone
import errno
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import fitz
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import publish_newspaper as publisher
from prism_paper import newspaper, storage


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    monkeypatch.delenv('PRISM_OPERATIONS_CONFIG', raising=False)
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'unused-config'))
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda path: SimpleNamespace(free=100_000_000))


def options(tmp_path):
    return SimpleNamespace(race_id='20301114-NAR-KOCHI-11', history=tmp_path / 'history',
        out=tmp_path / 'papers', config=None, resume=None, restore=[], assets_manifest=None,
        official_url=None, model='specialists', font=Path('/unused-synthetic-font'),
        visual_review=None, reviewed_pages='', reviewer=None)


def decision():
    return {'schema': 'prism.paper_storage_admission/v1', 'stage': 'paper_artifact_write',
            'status': 'DEFERRED_INSUFFICIENT_STORAGE', 'admitted': False,
            'free_bytes': 20_100_000, 'required_free_bytes': 21_000_000,
            'reserve_bytes': 20_000_000, 'estimate_only': True,
            'space_reserved': False, 'success_guaranteed': False}


def stored_inputs(args, monkeypatch):
    folder = args.history / args.race_id; folder.mkdir(parents=True)
    for name, value in {'racecard.json': {'entry_stage': 'DRAW_CONFIRMED'},
                        'v2.json': {'SYNTHETIC': 'retained-final'},
                        'roundtable-v1.json': {'SYNTHETIC': 'retained-roundtable'}}.items():
        (folder / name).write_text(json.dumps(value))
    originals = {p: p.read_bytes() for p in folder.iterdir()}
    payload = {'schema': 'prism.newspaper_inputs/v1', 'race_id': args.race_id,
               'executions': [], 'source_paths': {}, 'original_forecast_sha256': 'a' * 64,
               'scope': 'SYNTHETIC_STORAGE_ONLY'}
    def export(arguments, log):
        assert '--stdout-payload' in arguments and '--out' not in arguments
        return json.dumps(payload) + '\n'
    monkeypatch.setattr(publisher, 'run_command', export)
    monkeypatch.setattr(publisher, 'run_panel', Mock(side_effect=AssertionError('existing final reran models')))
    return originals


def fail_final_receipts(monkeypatch, err):
    save = publisher.save
    def intercepted(path, value):
        if Path(path).name in ('commands.json', 'publication-result.json', 'publication-state.json'):
            raise OSError(err, 'SYNTHETIC receipt write failure')
        save(path, value)
    monkeypatch.setattr(publisher, 'save', intercepted)


def test_startup_capacity_denies_before_history_edition_attempt_or_work(tmp_path, monkeypatch):
    args = options(tmp_path)
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda path: SimpleNamespace(free=21_999_999))
    work = Mock(side_effect=AssertionError('denied publication started work'))
    monkeypatch.setattr(publisher, 'prepare', work); monkeypatch.setattr(publisher, 'run_command', work)
    monkeypatch.setattr(publisher, 'render_newspaper', work)
    state = publisher.publish(args)
    assert state['status'] == 'INCOMPLETE' and state['edition'] is None
    row = state['paper_deferred'][0]
    assert row['required_free_bytes'] == 22_000_000 and row['working_allowance_bytes'] == 2_000_000
    assert row['reserve_bytes'] == 20_000_000 and row['estimate_only']
    assert not state['dependent_work_started'] and not args.history.exists() and not args.out.exists()
    work.assert_not_called()


def test_explicit_common_reserve_overrides_stale_environment_before_mkdir(tmp_path, monkeypatch):
    args = options(tmp_path); args.config = tmp_path / 'selected.json'
    stale = tmp_path / 'stale.json'
    for path, reserve in ((args.config, 60_000_000), (stale, 0)):
        path.write_text(json.dumps({'schema': 'prism.operations_config/v1',
                                   'storage_policy': {'reserve_bytes': reserve}}))
    monkeypatch.setenv('PRISM_OPERATIONS_CONFIG', str(stale))
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda path: SimpleNamespace(free=61_000_000))
    state = publisher.publish(args)
    assert state['paper_deferred'][0]['reserve_bytes'] == 60_000_000
    assert not args.history.exists() and not args.out.exists()


@pytest.mark.parametrize('state', [{'status': 'PUBLISHED'}, {'status': 'PROVISIONAL_PUBLISHED'},
                                  {'status': 'INCOMPLETE', 'published_at': '2030-11-13T00:00:00Z'}])
def test_published_immutability_precedes_capacity(tmp_path, monkeypatch, state):
    args = options(tmp_path); args.resume = tmp_path / 'retained'; args.resume.mkdir()
    path = args.resume / 'publication-state.json'; path.write_text(json.dumps(state)); before = path.read_bytes()
    monkeypatch.setattr(storage.shutil, 'disk_usage', Mock(side_effect=AssertionError('immutable paper probed capacity')))
    with pytest.raises(ValueError, match='immutable'):
        publisher.publish(args)
    assert path.read_bytes() == before and not args.history.exists()


def test_invalid_resume_identity_precedes_capacity_and_mkdir(tmp_path, monkeypatch):
    args = options(tmp_path); args.resume = tmp_path / 'retained'; args.resume.mkdir()
    path = args.resume / 'publication-state.json'
    path.write_text(json.dumps({'race_id': 'different-race', 'history': str(args.history), 'attempts': []}))
    monkeypatch.setattr(storage.shutil, 'disk_usage', Mock(side_effect=AssertionError('invalid resume probed capacity')))
    with pytest.raises(ValueError, match='identity or history'):
        publisher.publish(args)
    assert not args.history.exists()


@pytest.mark.parametrize('field', ['history', 'out'])
def test_existing_file_ancestor_is_ordinary_invalid_input_before_capacity(tmp_path, monkeypatch, field):
    args = options(tmp_path); ancestor = tmp_path / 'retained-file'; ancestor.write_bytes(b'SYNTHETIC original')
    setattr(args, field, ancestor / 'not-a-directory')
    monkeypatch.setattr(storage.shutil, 'disk_usage', Mock(side_effect=AssertionError('invalid directory probed capacity')))
    with pytest.raises((ValueError, NotADirectoryError), match='directory'):
        publisher.publish(args)
    assert ancestor.read_bytes() == b'SYNTHETIC original'


def test_directory_creation_enospc_retains_partial_without_starting_work(tmp_path, monkeypatch):
    args = options(tmp_path); original = Path.mkdir
    def mkdir(path, *a, **kw):
        if path.is_relative_to(args.out):
            raise OSError(errno.ENOSPC, 'SYNTHETIC startup full')
        return original(path, *a, **kw)
    monkeypatch.setattr(Path, 'mkdir', mkdir)
    work = Mock(side_effect=AssertionError('startup partial started work'))
    monkeypatch.setattr(publisher, 'run_command', work)
    state = publisher.publish(args)
    assert state['status'] == 'INCOMPLETE' and not state['resume_persisted']
    assert state['paper_deferred'][0]['storage_exhausted'] and args.history.is_dir()
    assert not state['dependent_work_started']; work.assert_not_called()


@pytest.mark.parametrize('err', [errno.ENOSPC, errno.EACCES])
def test_primary_render_deferral_survives_secondary_receipt_errors(tmp_path, monkeypatch, err):
    args = options(tmp_path); originals = stored_inputs(args, monkeypatch)
    primary = decision()
    monkeypatch.setattr(publisher, 'render_newspaper', Mock(side_effect=storage.PaperStorageAdmissionError(primary)))
    fail_final_receipts(monkeypatch, err)
    state = publisher.publish(args)
    assert state['status'] == 'INCOMPLETE' and state['paper_deferred'] == [primary]
    assert len(state['resume_write_errors']) == 3 and not state['resume_persisted']
    assert not state['checklist']['SAVE_RESUME'] and not state.get('published_at')
    assert all(path.read_bytes() == data for path, data in originals.items())
    assert bool(state.get('ordinary_errors')) == (err == errno.EACCES)
    monkeypatch.setattr(publisher, 'publish', lambda args: state)
    monkeypatch.setattr(sys, 'argv', ['publish_newspaper.py', '--race-id', args.race_id,
                                     '--history', str(args.history), '--out', str(args.out)])
    assert publisher.main() == (2 if err == errno.EACCES else 1)


def test_ordinary_primary_error_is_not_relabelled_by_secondary_enospc(tmp_path, monkeypatch):
    args = options(tmp_path); stored_inputs(args, monkeypatch)
    monkeypatch.setattr(publisher, 'render_newspaper', Mock(side_effect=ValueError('SYNTHETIC input mismatch')))
    fail_final_receipts(monkeypatch, errno.ENOSPC)
    state = publisher.publish(args)
    assert state['status'] == 'INCOMPLETE' and not state.get('paper_deferred')
    assert 'input mismatch' in state['blocking_reasons'][0] and len(state['resume_write_errors']) == 3


def test_nondefault_common_reserve_reaches_renderer_with_reused_forecast(tmp_path, monkeypatch):
    args = options(tmp_path); stored_inputs(args, monkeypatch); args.config = tmp_path / 'config.json'
    args.config.write_text(json.dumps({'schema': 'prism.operations_config/v1',
                                      'storage_policy': {'reserve_bytes': 123456}}))
    render = Mock(side_effect=storage.PaperStorageAdmissionError(decision()))
    monkeypatch.setattr(publisher, 'render_newspaper', render)
    state = publisher.publish(args)
    assert render.call_args.kwargs == {'reserve_bytes': 123456}
    assert state['paper_startup_admission']['reserve_bytes'] == 123456
    assert state['status'] == 'INCOMPLETE' and state['paper_deferred']


class SyntheticPaper:
    """Real small PDF/PNG encoding with no race, font, model or source input."""
    def __init__(self, payload, font_file):
        self.doc = fitz.open(); self.doc.new_page(width=160, height=220).insert_text((20, 35), 'SYNTHETIC RAM storage')
        self.chunks = ['SYNTHETIC']; self.orientation = []; self.page_sections = []
    def render(self): return self.doc
    def preserve_source_unicode(self): pass
    def subset_font(self): return {'status': 'SYNTHETIC_NO_FONT_SUBSETTING'}


def synthetic_renderer(monkeypatch):
    monkeypatch.setattr(newspaper, 'Newspaper', SyntheticPaper)
    return {'original_forecast_sha256': 'a' * 64}


def test_actual_ram_artifact_sizes_admitted_then_written_exclusively(tmp_path, monkeypatch):
    payload = synthetic_renderer(monkeypatch); output = tmp_path / 'new-paper'; decisions = []
    required = newspaper.require_render_storage
    def capture(path, sizes, **kw):
        value = required(path, sizes, **kw); decisions.append(value); return value
    monkeypatch.setattr(newspaper, 'require_render_storage', capture)
    pdf, pngs, layout = newspaper.render_newspaper(payload, output, '/unused', reserve_bytes=123456)
    files = [pdf, *pngs, output / 'layout.json']
    assert decisions[0]['payload_bytes'] == sum(path.stat().st_size for path in files)
    assert decisions[0]['artifact_files'] == 3 and len(decisions) == 4
    assert decisions[0]['required_free_bytes'] == (123456 + decisions[0]['block_rounded_estimate_bytes'] + 500000)
    with fitz.open(pdf) as saved:
        assert saved.page_count == 1 and 'SYNTHETIC' in saved[0].get_text()
        assert saved[0].get_pixmap(dpi=120, alpha=False).tobytes('png') == pngs[0].read_bytes()
    assert json.loads((output / 'layout.json').read_text()) == layout


def test_direct_renderer_denies_exact_artifacts_before_output_mkdir(tmp_path, monkeypatch):
    payload = synthetic_renderer(monkeypatch); output = tmp_path / 'no-output'
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda path: SimpleNamespace(free=20_499_999))
    with pytest.raises(storage.PaperStorageAdmissionError) as denied:
        newspaper.render_newspaper(payload, output, '/unused')
    assert denied.value.decision['payload_bytes'] > 0 and denied.value.decision['artifact_files'] == 3
    assert not output.exists()


@pytest.mark.parametrize('name', ['PRISM_M_PAPER.pdf', 'PRISM_M_PAPER_01.png', 'layout.json'])
def test_existing_artifact_conflict_precedes_capacity_and_render(tmp_path, monkeypatch, name):
    old = tmp_path / name; old.write_bytes(b'SYNTHETIC retained partial')
    render = Mock(side_effect=AssertionError('old artifact reached renderer'))
    monkeypatch.setattr(newspaper, 'Newspaper', render)
    monkeypatch.setattr(storage.shutil, 'disk_usage', Mock(side_effect=AssertionError('old artifact probed capacity')))
    with pytest.raises(ValueError, match='already contains artifacts'):
        newspaper.render_newspaper({}, tmp_path, '/unused')
    assert old.read_bytes() == b'SYNTHETIC retained partial'; render.assert_not_called()


def test_between_file_capacity_drop_retains_completed_pdf_and_truthful_partial(tmp_path, monkeypatch):
    payload = synthetic_renderer(monkeypatch); output = tmp_path / 'partial'; free = iter([100_000_000, 100_000_000, 0])
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda path: SimpleNamespace(free=next(free)))
    with pytest.raises(storage.PaperStorageAdmissionError) as denied:
        newspaper.render_newspaper(payload, output, '/unused')
    row = denied.value.decision; pdf = output / 'PRISM_M_PAPER.pdf'
    assert row['completed_new_files'] == [str(pdf)] and pdf.stat().st_size > 100
    assert row['partial_files_retained'] and not row['dependent_work_allowed']
    assert not list(output.glob('*.png')) and not (output / 'layout.json').exists()


def test_actual_png_enospc_retains_completed_and_partial_files(tmp_path, monkeypatch):
    payload = synthetic_renderer(monkeypatch); output = tmp_path / 'partial'; original = Path.open
    class PartialWriter:
        def __init__(self, stream): self.stream = stream
        def __enter__(self): self.stream.__enter__(); return self
        def __exit__(self, *args): return self.stream.__exit__(*args)
        def write(self, data):
            self.stream.write(data[:2]); self.stream.flush()
            raise OSError(errno.ENOSPC, 'SYNTHETIC PNG full')
    def open_file(path, mode='r', *a, **kw):
        stream = original(path, mode, *a, **kw)
        return PartialWriter(stream) if mode == 'xb' and path.suffix == '.png' else stream
    monkeypatch.setattr(Path, 'open', open_file)
    with pytest.raises(storage.PaperStorageAdmissionError) as denied:
        newspaper.render_newspaper(payload, output, '/unused')
    row = denied.value.decision
    assert row['storage_exhausted'] and row['errno'] == errno.ENOSPC
    assert len(row['completed_new_files']) == 1 and row['partial_files_retained']
    assert (output / 'PRISM_M_PAPER_01.png').stat().st_size == 2
    assert not (output / 'layout.json').exists()


def test_ordinary_artifact_permission_error_is_not_capacity_deferral(tmp_path, monkeypatch):
    payload = synthetic_renderer(monkeypatch); original = Path.open
    def denied(path, mode='r', *a, **kw):
        if mode == 'xb': raise PermissionError(errno.EACCES, 'SYNTHETIC denied')
        return original(path, mode, *a, **kw)
    monkeypatch.setattr(Path, 'open', denied)
    with pytest.raises(PermissionError):
        newspaper.render_newspaper(payload, tmp_path / 'output', '/unused')


def test_visual_signoff_small_json_does_not_use_startup_capacity_gate(tmp_path, monkeypatch):
    args = options(tmp_path); args.resume = tmp_path / 'synthetic-edition'; args.resume.mkdir()
    artifact = tmp_path / 'synthetic-existing.pdf'; artifact.write_bytes(b'SYNTHETIC existing artifact')
    inputs = tmp_path / 'synthetic-inputs.json'
    publisher.save(inputs, {'card': {'off_at': '2030-11-14T20:00:00+09:00'},
                            'forecast': {'saved_at': '2030-11-13T20:00:00+09:00'}})
    publisher.save(args.resume / 'publication-state.json', {'race_id': args.race_id,
        'status': 'PENDING_VISUAL_REVIEW', 'scope': 'SYNTHETIC_ONLY', 'pages': 1,
        'checklist': {name: True for name in publisher.STAGES}, 'paper_inputs': str(inputs),
        'artifacts': [{'path': str(artifact), 'sha256': publisher.sha(artifact)}]})
    args.reviewed_pages = '1'; args.reviewer = 'synthetic-test'; args.visual_review = 'SYNTHETIC fixture, no actual visual certification'
    monkeypatch.setattr(publisher, 'require_publication_storage', Mock(side_effect=AssertionError('review used startup gate')))
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda path: SimpleNamespace(free=21_999_999))
    state = publisher.review(args)
    assert state['status'] == 'PROVISIONAL_PUBLISHED' and artifact.read_bytes() == b'SYNTHETIC existing artifact'
