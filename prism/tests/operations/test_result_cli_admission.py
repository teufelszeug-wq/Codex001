"""Synthetic standalone result admission; all temporary data stays in RAM."""
from contextlib import ExitStack, redirect_stdout
import io
import json
import os
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import fetch_official_result as results
import storage_policy as storage


RAM_ROOT = '/dev/shm' if Path('/dev/shm').is_dir() else None
JRA_URL = 'https://www.jra.go.jp/JRADB/accessS.html?CNAME=pw01sde1003202603021120261108/0A'
SYNTHETIC_RESULT = {'schema': 'prism.official_result/v1',
                    'race_id': 'SYNTHETIC-RESULT-CLI', 'synthetic': True}


class ResultCliAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.directory = Path(self.stack.enter_context(TemporaryDirectory(dir=RAM_ROOT)))
        self.stack.enter_context(patch.object(results, 'read_jra',
            side_effect=AssertionError('synthetic CLI test must not reach JRA network')))
        self.stack.enter_context(patch.object(results, 'build_opener',
            side_effect=AssertionError('synthetic CLI test must not reach NAR network')))

    def invoke(self, arguments):
        output = io.StringIO()
        with patch.object(sys, 'argv', ['fetch_official_result.py', *map(str, arguments)]), \
                redirect_stdout(output):
            code = results.main()
        return code, output.getvalue()

    def policy(self, reserve=20_000_000):
        return {'reserve_bytes': reserve, 'new_forecast_bytes': 999_000_000,
                'config_path': None, 'policy_source': 'SYNTHETIC'}

    def assert_deferred(self, code, text):
        self.assertEqual(code, 1)
        decision = json.loads(text)
        self.assertEqual(decision['schema'], 'prism.settlement_storage_admission/v1')
        self.assertEqual(decision['status'], 'DEFERRED_INSUFFICIENT_STORAGE')
        self.assertEqual(decision['stage'], 'official_result_prepare')
        self.assertEqual(decision['pipeline_status'], 'OFFICIAL_RESULT_NOT_STARTED_DEFERRED_STORAGE')
        self.assertEqual(decision['required_free_bytes'], 27_000_000)
        self.assertFalse(decision['admitted'])
        for field in ('official_fetch_started', 'result_processing_started',
                      'result_created', 'raw_capture_started', 'space_reserved'):
            self.assertIs(decision[field], False, field)

    def test_low_output_without_raw_dir_preserves_originals_and_creates_nothing(self):
        retained = self.directory / 'retained.json'
        retained.write_bytes(b'SYNTHETIC retained original\n')
        out = self.directory / 'not-created' / 'result.json'
        before = retained.read_bytes()
        for available in (6_885_376, 26_999_999):
            with self.subTest(free_bytes=available), \
                    patch.object(results, 'load_storage_policy', create=True,
                                 return_value=self.policy()) as policy, \
                    patch.object(storage.shutil, 'disk_usage',
                                 return_value=SimpleNamespace(free=available)) as probe, \
                    patch.object(results, 'fetch',
                                 side_effect=AssertionError('fetch started before admission')) as fetch, \
                    patch.object(Path, 'mkdir',
                                 side_effect=AssertionError('denial created a directory')) as mkdir, \
                    patch.object(Path, 'open',
                                 side_effect=AssertionError('denial opened a file')) as opened:
                code, text = self.invoke(['--url', JRA_URL, '--out', out])
                self.assert_deferred(code, text)
                policy.assert_called_once_with(None)
                probe.assert_called_once_with(self.directory)
                fetch.assert_not_called()
                mkdir.assert_not_called()
                opened.assert_not_called()
            self.assertEqual(retained.read_bytes(), before)
            self.assertEqual(set(self.directory.iterdir()), {retained})

    def test_low_raw_destination_blocks_fetch_even_when_output_destination_is_admitted(self):
        output_directory = self.directory / 'output'
        raw_parent = self.directory / 'raw-filesystem'
        output_directory.mkdir()
        raw_parent.mkdir()
        out, raw_dir = output_directory / 'result.json', raw_parent / 'not-created' / 'raw'
        available = {output_directory: 27_000_000, raw_parent: 26_999_999}
        with patch.object(results, 'load_storage_policy', create=True,
                          return_value=self.policy()) as policy, \
                patch.object(storage.shutil, 'disk_usage',
                             side_effect=lambda path: SimpleNamespace(free=available[Path(path)])) as probe, \
                patch.object(results, 'fetch',
                             side_effect=AssertionError('fetch started before both destinations admitted')) as fetch, \
                patch.object(Path, 'mkdir',
                             side_effect=AssertionError('denial created a directory')) as mkdir, \
                patch.object(Path, 'open',
                             side_effect=AssertionError('denial opened a file')) as opened:
            code, text = self.invoke(['--url', JRA_URL, '--out', out, '--raw-dir', raw_dir])
            self.assert_deferred(code, text)
            policy.assert_called_once_with(None)
            self.assertEqual(probe.call_args_list, [call(output_directory), call(raw_parent)])
            fetch.assert_not_called()
            mkdir.assert_not_called()
            opened.assert_not_called()
        self.assertFalse(out.exists())
        self.assertEqual(set(raw_parent.iterdir()), set())

    def test_exact_27M_and_below_40M_save_without_raw_dir(self):
        for available in (27_000_000, 39_999_999):
            with self.subTest(free_bytes=available):
                out = self.directory / f'result-{available}.json'
                with patch.object(results, 'load_storage_policy', create=True,
                                  return_value=self.policy()) as policy, \
                        patch.object(storage.shutil, 'disk_usage',
                                     return_value=SimpleNamespace(free=available)) as probe, \
                        patch.object(results, 'fetch', return_value=SYNTHETIC_RESULT) as fetch:
                    code, _ = self.invoke(['--url', JRA_URL, '--out', out])
                self.assertIn(code, (None, 0))
                self.assertEqual(json.loads(out.read_text()), SYNTHETIC_RESULT)
                self.assertTrue(out.read_bytes().endswith(b'\n'))
                policy.assert_called_once_with(None)
                probe.assert_called_once_with(self.directory)
                fetch.assert_called_once_with(JRA_URL, raw_dir=None)

    def test_existing_file_and_dangling_symlink_are_rejected_before_policy_or_fetch(self):
        for kind in ('file', 'dangling-symlink'):
            with self.subTest(kind=kind):
                out = self.directory / f'{kind}.json'
                if kind == 'file':
                    out.write_bytes(b'SYNTHETIC immutable output\n')
                else:
                    out.symlink_to(self.directory / 'absent-target.json')
                with patch.object(results, 'load_storage_policy', create=True,
                                  side_effect=AssertionError('existing output loaded policy')) as policy, \
                        patch.object(results, 'assess_settlement_storage', create=True,
                                     side_effect=AssertionError('existing output probed capacity')) as assess, \
                        patch.object(results, 'fetch',
                                     side_effect=AssertionError('existing output fetched source')) as fetch:
                    with self.assertRaises(FileExistsError):
                        self.invoke(['--url', JRA_URL, '--out', out])
                policy.assert_not_called()
                assess.assert_not_called()
                fetch.assert_not_called()
                if kind == 'file':
                    self.assertEqual(out.read_bytes(), b'SYNTHETIC immutable output\n')
                else:
                    self.assertTrue(out.is_symlink())
                    self.assertFalse(out.exists())

    def test_verify_result_is_read_only_and_bypasses_config_and_admission(self):
        saved, card = self.directory / 'saved.json', self.directory / 'card.json'
        saved_result = {**SYNTHETIC_RESULT, 'actual_publication_time': None}
        saved.write_text(json.dumps(saved_result), encoding='utf-8')
        card.write_text('{"synthetic": true}', encoding='utf-8')
        before = {path: path.read_bytes() for path in (saved, card)}
        with patch.object(results, 'load_storage_policy', create=True,
                          side_effect=AssertionError('verification loaded a policy')) as policy, \
                patch.object(results, 'assess_settlement_storage', create=True,
                             side_effect=AssertionError('verification checked admission')) as assess, \
                patch.object(results, 'fetch', side_effect=AssertionError('verification fetched')) as fetch, \
                patch.object(results, 'verify_saved_source', return_value=True) as verify, \
                patch.object(Path, 'mkdir', side_effect=AssertionError('verification created a directory')) as mkdir:
            code, text = self.invoke(['--verify-result', saved, '--card', card,
                                      '--config', self.directory / 'absent-config.json'])
        self.assertIn(code, (None, 0))
        self.assertTrue(json.loads(text)['raw_source_verified'])
        verify.assert_called_once_with(saved_result, self.directory, card={'synthetic': True})
        for operation in (policy, assess, fetch, mkdir):
            operation.assert_not_called()
        self.assertEqual(before, {path: path.read_bytes() for path in (saved, card)})

    def test_explicit_policy_is_loaded_once_and_shared_by_both_destination_checks(self):
        output_directory, raw_parent = self.directory / 'output', self.directory / 'raw-parent'
        output_directory.mkdir()
        raw_parent.mkdir()
        out, raw_dir = output_directory / 'result.json', raw_parent / 'missing' / 'raw'
        config = self.directory / 'operations.json'
        config.write_text(json.dumps({'schema': 'prism.operations_config/v1',
            'storage_policy': {'reserve_bytes': 7, 'new_forecast_bytes': 999_000_000}}))
        with patch.object(results, 'load_storage_policy', create=True,
                          wraps=storage.load_storage_policy) as policy, \
                patch.object(results, 'assess_settlement_storage', create=True,
                             wraps=storage.assess_settlement_storage) as assess, \
                patch.object(storage.shutil, 'disk_usage',
                             return_value=SimpleNamespace(free=7_000_007)) as probe, \
                patch.object(results, 'fetch', return_value=SYNTHETIC_RESULT) as fetch:
            code, _ = self.invoke(['--url', JRA_URL, '--out', out,
                                  '--raw-dir', raw_dir, '--config', config])
        self.assertIn(code, (None, 0))
        policy.assert_called_once_with(config)
        self.assertEqual(assess.call_args_list, [
            call(output_directory, reserve_bytes=7, max_source_bytes=3_000_000),
            call(raw_dir, reserve_bytes=7, max_source_bytes=3_000_000)])
        self.assertEqual(probe.call_args_list, [call(output_directory), call(raw_parent)])
        fetch.assert_called_once_with(JRA_URL, raw_dir=raw_dir)
        self.assertEqual(json.loads(out.read_text()), SYNTHETIC_RESULT)
        self.assertFalse(raw_dir.exists())

    def quoted_tilde_fixture(self, name):
        cwd, home = self.directory / 'cwd', self.directory / 'mock-home'
        literal = cwd / '~' / name
        for path in (literal, home / name, cwd / 'safe-out'):
            path.mkdir(parents=True, exist_ok=True)
        previous = Path.cwd()
        self.addCleanup(os.chdir, previous)
        os.chdir(cwd)
        return cwd, home, literal

    def test_quoted_tilde_output_probes_literal_writer_directory(self):
        _, home, literal = self.quoted_tilde_fixture('out')
        out = Path('~/out/result.json')
        with patch.dict(os.environ, {'HOME': str(home)}), \
                patch.object(results, 'load_storage_policy', return_value=self.policy()), \
                patch.object(storage.shutil, 'disk_usage',
                             side_effect=lambda path: SimpleNamespace(
                                 free=6_885_376 if Path(path) == literal else 27_000_000)) as probe, \
                patch.object(results, 'fetch',
                             side_effect=AssertionError('literal low-space output fetched')) as fetch, \
                patch.object(Path, 'mkdir',
                             side_effect=AssertionError('denial created a directory')) as mkdir, \
                patch.object(Path, 'open',
                             side_effect=AssertionError('denial opened a file')) as opened:
            code, text = self.invoke(['--url', JRA_URL, '--out', out])
            self.assert_deferred(code, text)
            self.assertEqual(json.loads(text)['probe_directory'], str(literal))
            probe.assert_called_once_with(literal)
            fetch.assert_not_called()
            mkdir.assert_not_called()
            opened.assert_not_called()
        self.assertFalse(out.exists())
        self.assertEqual(list(literal.iterdir()), [])
        self.assertEqual(list((home / 'out').iterdir()), [])

    def test_quoted_tilde_raw_destination_probes_literal_writer_directory(self):
        cwd, home, literal = self.quoted_tilde_fixture('raw')
        out, raw_dir = cwd / 'safe-out' / 'result.json', Path('~/raw')
        with patch.dict(os.environ, {'HOME': str(home)}), \
                patch.object(results, 'load_storage_policy', return_value=self.policy()), \
                patch.object(storage.shutil, 'disk_usage',
                             side_effect=lambda path: SimpleNamespace(
                                 free=6_885_376 if Path(path) == literal else 27_000_000)) as probe, \
                patch.object(results, 'fetch',
                             side_effect=AssertionError('literal low-space raw destination fetched')) as fetch, \
                patch.object(Path, 'mkdir',
                             side_effect=AssertionError('denial created a directory')) as mkdir, \
                patch.object(Path, 'open',
                             side_effect=AssertionError('denial opened a file')) as opened:
            code, text = self.invoke(['--url', JRA_URL, '--out', out, '--raw-dir', raw_dir])
            self.assert_deferred(code, text)
            self.assertEqual(json.loads(text)['probe_directory'], str(literal))
            self.assertEqual(probe.call_args_list, [call(cwd / 'safe-out'), call(literal)])
            fetch.assert_not_called()
            mkdir.assert_not_called()
            opened.assert_not_called()
        self.assertFalse(out.exists())
        self.assertEqual(list(literal.iterdir()), [])
        self.assertEqual(list((home / 'raw').iterdir()), [])

    def test_script_entrypoint_exits_one_for_a_structured_storage_deferral(self):
        out = self.directory / 'result.json'
        output = io.StringIO()
        with patch.object(sys, 'argv', ['fetch_official_result.py', '--url', JRA_URL, '--out', str(out)]), \
                patch.object(storage, 'load_storage_policy', return_value=self.policy()), \
                patch.object(storage.shutil, 'disk_usage', return_value=SimpleNamespace(free=26_999_999)), \
                patch('fetch_jra_racecard.read_jra',
                      side_effect=AssertionError('script reached network before admission')) as reader, \
                patch.object(Path, 'mkdir', side_effect=AssertionError('script denial made a directory')), \
                patch.object(Path, 'open', side_effect=AssertionError('script denial opened a file')), \
                redirect_stdout(output):
            with self.assertRaises(SystemExit) as stopped:
                runpy.run_path(results.__file__, run_name='__main__')
        self.assert_deferred(stopped.exception.code, output.getvalue())
        reader.assert_not_called()
        self.assertFalse(out.exists())


if __name__ == '__main__':
    unittest.main()
