"""SYNTHETIC RAM-only research pair I/O; no original forecasts/publications."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
import errno
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]
import render_research_paper as cli
from prism_paper import storage

_spec = importlib.util.spec_from_file_location('research_storage_compat_fixture',
                                              Path(__file__).with_name('test_research.py'))
_fixture_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_fixture_module)


class ResearchStorageTests(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory(prefix='prism-research-SYNTHETIC-', dir='/dev/shm')
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)
        self.environment = patch.dict(os.environ, {'XDG_CONFIG_HOME': str(self.root / 'xdg')})
        self.environment.start(); self.addCleanup(self.environment.stop)
        self.saved_env = os.environ.pop('PRISM_OPERATIONS_CONFIG', None)
        self.addCleanup(self.restore_env)
        self.space = patch.object(storage.shutil, 'disk_usage', return_value=SimpleNamespace(free=100_000_000))
        self.disk = self.space.start(); self.addCleanup(self.space.stop)
        self.dto, self.report = _fixture_module.fixture()
        self.html = cli.render_research_paper(self.dto, self.report)

    def restore_env(self):
        if self.saved_env is not None:
            os.environ['PRISM_OPERATIONS_CONFIG'] = self.saved_env
        else:
            os.environ.pop('PRISM_OPERATIONS_CONFIG', None)

    def data(self):
        return ((json.dumps(self.dto, ensure_ascii=False, indent=2) + '\n').encode('utf-8'),
                self.html.encode('utf-8'))

    def required(self, reserve=20_000_000, missing_directories=1):
        return reserve + sum(((len(data) + 4095) // 4096) * 4096 for data in self.data()) + (2 + missing_directories) * 8192

    def config(self, name, reserve):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'schema': 'prism.operations_config/v1',
                                    'storage_policy': {'reserve_bytes': reserve}}))
        return path

    def main_args(self, target):
        january = self.root / 'january.json'; january.write_text(json.dumps([{'race_id': self.dto['race_id']}]))
        report = self.root / 'report.json'; report.write_text(json.dumps(self.report))
        bootstrap = self.root / 'bootstrap.json'; bootstrap.write_text('[]')
        models = self.root / 'models.json'; models.write_text('{"plus_both": {}}')
        return ['--january', str(january), '--bootstrap', str(bootstrap), '--database', str(self.root / 'absent.db'),
                '--report', str(report), '--models', str(models), '--out', str(target)]

    def invoke(self, args):
        stdout, stderr = io.StringIO(), io.StringIO()
        rows = [{'race_id': self.dto['race_id'], 'date': self.dto['date']}]
        with patch.object(cli, 'load_observations', return_value={}), \
                patch.object(cli, 'build_rows', return_value=rows), \
                patch.object(cli, 'research_paper_dto', return_value=self.dto), \
                redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main(args)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_exact_utf8_pair_and_existing_unrelated_directory_content(self):
        target = self.root / 'paper'; target.mkdir(); (target / 'unrelated').write_bytes(b'SYNTHETIC retained')
        result = cli.write_research_artifacts(target, self.dto, self.html)
        self.assertTrue(result['artifacts_saved'])
        for name, data, row in zip(cli.OUTPUT_NAMES, self.data(), result['artifacts']):
            self.assertEqual((target / name).read_bytes(), data)
            self.assertEqual(row['sha256'], sha256(data).hexdigest())
            self.assertEqual(row['bytes'], len(data))
        self.assertEqual((target / 'unrelated').read_bytes(), b'SYNTHETIC retained')
        decision = result['paper_storage_admission']
        self.assertEqual(decision['stage'], 'research_paper_artifact_write')
        self.assertEqual(decision['payload_bytes'], sum(map(len, self.data())))
        self.assertEqual(decision['required_free_bytes'], self.required(missing_directories=0))
        self.assertEqual(decision['metadata_allowance_bytes'], 16384)
        self.assertEqual(decision['directory_allowance_bytes'], 0)
        self.assertEqual(decision['missing_directory_count'], 0)
        self.assertIn('JSON/HTML', decision['payload_basis']); self.assertNotIn('PDF', decision['payload_basis'])
        self.assertFalse(decision['space_reserved']); self.assertFalse(decision['success_guaranteed'])
        self.assertGreater(len(self.data()[1]), len(self.html))
        self.assertFalse(list(target.glob('*.tmp')))

    def test_complete_pair_boundary_denies_before_mkdir_or_temp(self):
        target = self.root / 'new-parent' / 'paper'; required = self.required(missing_directories=2)
        self.disk.return_value.free = required - 1
        with patch.object(Path, 'mkdir', side_effect=AssertionError('mkdir before admission')):
            with self.assertRaises(storage.PaperStorageAdmissionError) as caught:
                cli.write_research_artifacts(target, self.dto, self.html)
        self.assertEqual(caught.exception.decision['required_free_bytes'], required)
        self.assertEqual(caught.exception.decision['missing_directory_count'], 2)
        self.assertFalse(target.parent.exists()); self.assertFalse(list(self.root.rglob('*.tmp')))
        self.disk.return_value.free = required
        self.assertTrue(cli.write_research_artifacts(target, self.dto, self.html)['artifacts_saved'])

    def test_separate_rounding_and_invalid_size_contract(self):
        decision = storage.require_research_storage(self.root, [1, 4097], reserve_bytes=20_000_000)
        self.assertEqual(decision['block_rounded_estimate_bytes'], 4096 + 8192)
        self.assertEqual(decision['required_free_bytes'], 20_000_000 + 4096 + 8192 + 2 * 8192)
        for sizes in ([1], [1, 2, 3], [True, 1], [1, -1], [1, 1.0]):
            with self.subTest(sizes=sizes), self.assertRaises(ValueError):
                storage.require_research_storage(self.root, sizes)

    def test_common_explicit_environment_standard_config_precedence(self):
        standard = self.config('xdg/prism/operations.json', 31_000_000)
        environment = self.config('environment.json', 32_000_000)
        explicit = self.config('explicit.json', 33_000_000)
        standard_result = cli.write_research_artifacts(self.root / 'standard', self.dto, self.html)
        self.assertEqual(standard_result['paper_storage_admission']['reserve_bytes'], 31_000_000)
        os.environ['PRISM_OPERATIONS_CONFIG'] = str(environment)
        env_result = cli.write_research_artifacts(self.root / 'environment', self.dto, self.html)
        self.assertEqual(env_result['paper_storage_admission']['reserve_bytes'], 32_000_000)
        explicit_result = cli.write_research_artifacts(self.root / 'explicit', self.dto, self.html, explicit)
        self.assertEqual(explicit_result['paper_storage_admission']['reserve_bytes'], 33_000_000)
        self.assertTrue(standard.is_file())

    def test_invalid_configuration_never_makes_output(self):
        config = self.config('bad-config.json', True); target = self.root / 'new'
        with self.assertRaises(ValueError):
            cli.write_research_artifacts(target, self.dto, self.html, config)
        self.assertFalse(target.exists())

    def test_existing_or_dangling_named_original_precedes_config_and_data(self):
        for number, (name, kind) in enumerate((n, k) for n in cli.OUTPUT_NAMES for k in ('existing', 'dangling', 'directory')):
            with self.subTest(name=name, kind=kind):
                target = self.root / str(number); target.mkdir(); original = target / name
                if kind == 'existing': original.write_bytes(b'SYNTHETIC original')
                elif kind == 'dangling': original.symlink_to(target / 'absent')
                else: original.mkdir()
                with patch.object(cli, 'load_storage_policy', side_effect=AssertionError('config loaded')):
                    with self.assertRaises(FileExistsError):
                        cli.write_research_artifacts(target, object(), None, self.root / 'missing-config')
                if kind == 'existing': self.assertEqual(original.read_bytes(), b'SYNTHETIC original')
                if kind == 'dangling': self.assertTrue(original.is_symlink()); self.assertFalse(original.exists())
                self.assertEqual(len(list(target.iterdir())), 1)

    def test_invalid_raw_ancestor_and_empty_out_precede_inputs(self):
        parent = self.root / 'parent-file'; parent.write_bytes(b'SYNTHETIC retained')
        broken = self.root / 'dangling-parent'; broken.symlink_to(self.root / 'absent-parent')
        for target in ('', parent / 'paper', broken / 'paper'):
            with self.subTest(target=str(target)):
                args = sum((['--' + name, '/SYNTHETIC/absent'] for name in ('january', 'bootstrap', 'database', 'report', 'models')), [])
                args += ['--out', str(target), '--config', '/SYNTHETIC/missing-config']
                code, stdout, stderr = self.invoke(args)
                self.assertEqual(code, 2); self.assertEqual(stdout, '')
                self.assertNotIn('No such file', stderr)
        self.assertEqual(parent.read_bytes(), b'SYNTHETIC retained'); self.assertTrue(broken.is_symlink())

    def test_whole_checkout_and_resolved_alias_excluded_before_input(self):
        alias = self.root / 'checkout-alias'; alias.symlink_to(cli.PUBLIC_REPOSITORY, target_is_directory=True)
        for target in (cli.PUBLIC_REPOSITORY / 'synthetic-private-output', alias / 'synthetic-private-output'):
            args = sum((['--' + name, '/SYNTHETIC/absent'] for name in ('january', 'bootstrap', 'database', 'report', 'models')), [])
            code, stdout, stderr = self.invoke(args + ['--out', str(target), '--config', '/SYNTHETIC/missing'])
            self.assertEqual(code, 2); self.assertEqual(stdout, ''); self.assertIn('outside public repository', stderr)
        self.assertFalse((cli.PUBLIC_REPOSITORY / 'synthetic-private-output').exists())

    def test_main_legacy_success_after_real_renderer_and_exact_pair(self):
        target = self.root / 'paper'
        code, stdout, stderr = self.invoke(self.main_args(target))
        self.assertEqual(code, 0); self.assertEqual(stderr, '')
        self.assertEqual(json.loads(stdout), {'race_id': self.dto['race_id'], 'runners': 2,
            'pages': 4, 'html': str(target / cli.OUTPUT_NAMES[1])})
        self.assertEqual((target / cli.OUTPUT_NAMES[1]).read_text().count('data-page='), 4)

    def test_main_capacity_receipt_no_success_and_no_new_directory(self):
        target = self.root / 'paper'; self.disk.return_value.free = 16_000_000
        code, stdout, stderr = self.invoke(self.main_args(target)); result = json.loads(stdout)
        self.assertEqual(code, 1); self.assertEqual(stderr, '')
        self.assertEqual(result['status'], 'INCOMPLETE'); self.assertFalse(result['artifacts_saved'])
        self.assertFalse(result['artifact_writes_started']); self.assertFalse(result['dependent_work_allowed'])
        self.assertEqual(result['paper_deferred'][0]['required_free_bytes'], self.required())
        self.assertNotIn('html', result); self.assertFalse(target.exists())

    def test_actual_readonly_sqlite_failure_is_ordinary_two_without_output_or_database(self):
        target = self.root / 'paper'; args = self.main_args(target)
        stdout, stderr = io.StringIO(), io.StringIO()
        # This exercises sqlite's real mode=ro failure, not a mocked exception.
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main(args)
        self.assertEqual(code, 2); self.assertEqual(stdout.getvalue(), '')
        self.assertIn('OperationalError', stderr.getvalue())
        self.assertNotIn('Traceback', stderr.getvalue())
        self.assertFalse(target.exists()); self.assertFalse((self.root / 'absent.db').exists())

    def test_renderer_validation_is_not_bypassed(self):
        target = self.root / 'paper'; self.dto['runners'][0]['p_win'] = .9
        with patch.object(cli, 'load_storage_policy', side_effect=AssertionError('config loaded')):
            code, stdout, stderr = self.invoke(self.main_args(target))
        self.assertEqual(code, 2); self.assertEqual(stdout, ''); self.assertIn('ValueError', stderr)
        self.assertFalse(target.exists())

    def test_mkdir_enospc_is_typed_and_retains_created_directory(self):
        target = self.root / 'paper'; original = Path.mkdir
        def mkdir(path, *args, **kwargs):
            original(path, *args, **kwargs)
            if path == target: raise OSError(errno.ENOSPC, 'SYNTHETIC full')
        with patch.object(Path, 'mkdir', mkdir):
            with self.assertRaises(storage.PaperStorageAdmissionError) as caught:
                cli.write_research_artifacts(target, self.dto, self.html)
        decision = caught.exception.decision
        self.assertTrue(decision['storage_exhausted']); self.assertTrue(decision['partial_files_retained'])
        self.assertEqual(decision['completed_new_files'], []); self.assertTrue(target.is_dir())
        self.assertEqual(list(target.iterdir()), [])

    def test_partial_temporary_write_enospc_retained(self):
        target = self.root / 'paper'; original = Path.open
        class Partial:
            def __init__(self, path): self.stream = original(path, 'xb')
            def __enter__(self): return self
            def __exit__(self, *args): self.stream.close()
            def write(self, data): self.stream.write(data[:7]); raise OSError(errno.ENOSPC, 'SYNTHETIC full')
        def open_file(path, mode='r', *args, **kwargs):
            return Partial(path) if mode == 'xb' else original(path, mode, *args, **kwargs)
        with patch.object(Path, 'open', open_file):
            with self.assertRaises(storage.PaperStorageAdmissionError) as caught:
                cli.write_research_artifacts(target, self.dto, self.html)
        decision = caught.exception.decision
        temporary = Path(decision['temporary_path'])
        self.assertEqual(temporary.read_bytes(), self.data()[0][:7]); self.assertFalse(decision['target_committed'])
        self.assertTrue(decision['partial_files_retained']); self.assertFalse((target / cli.OUTPUT_NAMES[0]).exists())

    def test_second_link_enospc_keeps_first_and_unlinked_second_temp(self):
        target = self.root / 'paper'; link = os.link
        def link_file(source, destination, *args, **kwargs):
            if Path(destination).name == cli.OUTPUT_NAMES[1]: raise OSError(errno.ENOSPC, 'SYNTHETIC full')
            return link(source, destination, *args, **kwargs)
        with patch.object(os, 'link', link_file):
            with self.assertRaises(storage.PaperStorageAdmissionError) as caught:
                cli.write_research_artifacts(target, self.dto, self.html)
        decision = caught.exception.decision
        self.assertEqual(decision['completed_new_files'], [str(target / cli.OUTPUT_NAMES[0])])
        self.assertEqual((target / cli.OUTPUT_NAMES[0]).read_bytes(), self.data()[0])
        self.assertEqual(Path(decision['temporary_path']).read_bytes(), self.data()[1])
        self.assertFalse(decision['target_committed']); self.assertFalse((target / cli.OUTPUT_NAMES[1]).exists())

    def test_cleanup_enospc_after_second_link_is_not_complete_pair_success(self):
        target = self.root / 'paper'; unlink = Path.unlink
        def unlink_file(path, *args, **kwargs):
            if path.name.startswith(cli.OUTPUT_NAMES[1] + '.') and path.name.endswith('.tmp'):
                raise OSError(errno.ENOSPC, 'SYNTHETIC cleanup full')
            return unlink(path, *args, **kwargs)
        with patch.object(Path, 'unlink', unlink_file):
            code, stdout, stderr = self.invoke(self.main_args(target))
        result = json.loads(stdout); decision = result['paper_deferred'][0]
        self.assertEqual(code, 1); self.assertEqual(stderr, ''); self.assertFalse(result['artifacts_saved'])
        self.assertTrue(result['artifact_writes_started']); self.assertTrue(decision['target_committed'])
        self.assertEqual(decision['completed_new_files'], [str(target / n) for n in cli.OUTPUT_NAMES])
        self.assertTrue(Path(decision['temporary_path']).is_file())
        for name, data in zip(cli.OUTPUT_NAMES, self.data()): self.assertEqual((target / name).read_bytes(), data)

    def test_racing_first_target_is_never_replaced(self):
        target = self.root / 'paper'; link = os.link
        def race(source, destination, *args, **kwargs):
            Path(destination).write_bytes(b'SYNTHETIC concurrent original')
            return link(source, destination, *args, **kwargs)
        with patch.object(os, 'link', race), self.assertRaises(FileExistsError):
            cli.write_research_artifacts(target, self.dto, self.html)
        self.assertEqual((target / cli.OUTPUT_NAMES[0]).read_bytes(), b'SYNTHETIC concurrent original')
        self.assertFalse((target / cli.OUTPUT_NAMES[1]).exists()); self.assertEqual(len(list(target.glob('*.tmp'))), 1)

    def test_racing_second_target_retains_first_and_ordinary_error(self):
        target = self.root / 'paper'; link = os.link
        def race(source, destination, *args, **kwargs):
            if Path(destination).name == cli.OUTPUT_NAMES[1]: Path(destination).write_bytes(b'SYNTHETIC concurrent HTML')
            return link(source, destination, *args, **kwargs)
        with patch.object(os, 'link', race): code, stdout, stderr = self.invoke(self.main_args(target))
        self.assertEqual(code, 2); self.assertEqual(stdout, ''); self.assertIn('FileExistsError', stderr)
        self.assertEqual((target / cli.OUTPUT_NAMES[0]).read_bytes(), self.data()[0])
        self.assertEqual((target / cli.OUTPUT_NAMES[1]).read_bytes(), b'SYNTHETIC concurrent HTML')
        self.assertEqual(len(list(target.glob('*.tmp'))), 1)

    def test_ordinary_second_write_failure_emits_no_success(self):
        target = self.root / 'paper'; write = cli._write_paper_bytes
        def failing(path, data, **kwargs):
            if path.name == cli.OUTPUT_NAMES[1]: raise OSError(errno.EIO, 'SYNTHETIC ordinary failure')
            return write(path, data, **kwargs)
        with patch.object(cli, '_write_paper_bytes', failing): code, stdout, stderr = self.invoke(self.main_args(target))
        self.assertEqual(code, 2); self.assertEqual(stdout, ''); self.assertIn('OSError', stderr)
        self.assertEqual((target / cli.OUTPUT_NAMES[0]).read_bytes(), self.data()[0])
        self.assertFalse((target / cli.OUTPUT_NAMES[1]).exists())

    def test_actual_readback_mismatch_stops_before_second_artifact(self):
        target = self.root / 'paper'; read = Path.read_bytes
        def mismatch(path):
            return b'SYNTHETIC mismatched readback' if path == target / cli.OUTPUT_NAMES[0] else read(path)
        with patch.object(Path, 'read_bytes', mismatch), self.assertRaisesRegex(ValueError, 'readback mismatch'):
            cli.write_research_artifacts(target, self.dto, self.html)
        self.assertEqual((target / cli.OUTPUT_NAMES[0]).read_bytes(), self.data()[0])
        self.assertFalse((target / cli.OUTPUT_NAMES[1]).exists())

    def test_unsaved_writer_response_cannot_produce_success(self):
        target = self.root / 'paper'
        with patch.object(cli, '_write_paper_bytes', return_value={'artifact_saved': True}):
            code, stdout, stderr = self.invoke(self.main_args(target))
        self.assertEqual(code, 2); self.assertEqual(stdout, ''); self.assertIn('readback mismatch', stderr)
        self.assertEqual(list(target.iterdir()), [])

    def test_changed_first_artifact_during_second_commit_cannot_be_pair_success(self):
        target = self.root / 'paper'; link = os.link
        def changed(source, destination, *args, **kwargs):
            result = link(source, destination, *args, **kwargs)
            if Path(destination).name == cli.OUTPUT_NAMES[1]:
                (target / cli.OUTPUT_NAMES[0]).write_bytes(b'SYNTHETIC changed after first readback')
            return result
        with patch.object(os, 'link', changed): code, stdout, stderr = self.invoke(self.main_args(target))
        self.assertEqual(code, 2); self.assertEqual(stdout, ''); self.assertIn('pair readback mismatch', stderr)
        self.assertEqual((target / cli.OUTPUT_NAMES[0]).read_bytes(), b'SYNTHETIC changed after first readback')
        self.assertEqual((target / cli.OUTPUT_NAMES[1]).read_bytes(), self.data()[1])

    def test_standalone_no_site_cli_prioritizes_existing_out_and_creates_no_bytecode(self):
        target = self.root / 'paper'; target.mkdir(); original = target / cli.OUTPUT_NAMES[1]
        original.write_bytes(b'SYNTHETIC retained original')
        args = sum((['--' + name, '/SYNTHETIC/absent'] for name in ('january', 'bootstrap', 'database', 'report', 'models')), [])
        command = [sys.executable, '-S', str(ROOT / 'scripts/render_research_paper.py'), *args,
                   '--out', str(target), '--config', '/SYNTHETIC/missing']
        env = dict(os.environ); env.pop('PYTHONPATH', None); env.pop('PYTHONDONTWRITEBYTECODE', None)
        before = set(ROOT.rglob('*.pyc'))
        result = subprocess.run(command, capture_output=True, text=True, env=env, check=False)
        self.assertEqual(result.returncode, 2); self.assertEqual(result.stdout, '')
        self.assertIn('FileExistsError', result.stderr); self.assertNotIn('No such file', result.stderr)
        self.assertEqual(original.read_bytes(), b'SYNTHETIC retained original')
        self.assertEqual(set(ROOT.rglob('*.pyc')), before)


if __name__ == '__main__':
    unittest.main()
