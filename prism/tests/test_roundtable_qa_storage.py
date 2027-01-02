"""Synthetic RAM-only legacy QA persistence checks; no real race or training."""
from contextlib import redirect_stderr, redirect_stdout
import errno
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

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts'), str(ROOT / 'src')]
import qa_roundtable as qa
from prism_paper import storage
import storage_policy


class LegacyQAStorage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='prism-qa-storage-SYNTHETIC-', dir='/dev/shm')
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.environment = patch.dict(os.environ, {
            'PRISM_OPERATIONS_CONFIG': '', 'XDG_CONFIG_HOME': str(self.directory / 'unused-config')})
        self.environment.start(); self.addCleanup(self.environment.stop)
        self.disk = patch.object(storage.shutil, 'disk_usage', return_value=SimpleNamespace(free=100_000_000))
        self.disk.start(); self.addCleanup(self.disk.stop)
        bytecode = sys.dont_write_bytecode
        self.addCleanup(setattr, sys, 'dont_write_bytecode', bytecode)
        self.card = {'race_id': 'SYNTHETIC-日本語🐎', 'off_at': '2030-11-15T15:00:00+09:00',
                     'runners': [{'horse_name': '合成馬'}]}
        self.characters = [
            {'url': 'https://example.com/SYNTHETIC/editor', 'name': '篠宮律'},
            {'url': 'https://example.com/SYNTHETIC/rio', 'name': 'りお'}]
        speeches = [dict(character_url=person['url'], name=person['name'], character_version='SYNTHETIC-v1',
                        verified_at='2030-11-14T12:00:00+09:00', text='合成馬', execution_mode='assembled')
                    for person in self.characters]
        self.discussion = {'race_id': self.card['race_id'], 'completed_at': '2030-11-14T13:00:00+09:00',
                           'topics': [{'title': title, 'speeches': speeches} for title in qa.REQUIRED_TOPICS]}
        self.inputs = []
        for name, value in [('racecard', self.card), ('roundtable', self.discussion), ('characters', self.characters)]:
            path = self.directory / (name + '.json')
            path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
            self.inputs.extend(['--' + name, str(path)])
        self.report = {'schema': 'prism.roundtable_qa/v1', 'race_id': self.card['race_id'], 'status': 'PASS',
                       'runner_count': 1, 'topics': 5, 'speeches': 10, 'characters_verified': 2,
                       'characters_in_speeches': 2, 'text_chars': 39, 'missing_horses': [],
                       'failures': [], 'independent_execution_claims': 0}
        self.output = json.dumps(self.report, ensure_ascii=False, indent=2) + '\n'

    def main(self, *extra, inputs=None):
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(sys, 'argv', ['qa_roundtable.py', *(self.inputs if inputs is None else inputs), *extra]), \
                redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                code = qa.main()
            except SystemExit as error:
                code = error.code
        return code, stdout.getvalue(), stderr.getvalue()

    def config(self, name, reserve):
        path = self.directory / name
        path.write_text(json.dumps({'schema': 'prism.operations_config/v1',
                                    'storage_policy': {'reserve_bytes': reserve}}), encoding='utf-8')
        return path

    def test_exact_utf8_success_preserves_legacy_stdout(self):
        path = self.directory / 'saved-report.json'
        code, stdout, stderr = self.main('--out', str(path))
        self.assertEqual((code, stdout, stderr), (0, self.output, ''))
        self.assertEqual(path.read_bytes(), self.output.encode('utf-8'))
        self.assertGreater(len(path.read_bytes()), len(self.output))
        self.assertEqual(list(self.directory.glob('*.tmp')), [])

    def test_capacity_boundary_defers_before_any_temporary_open(self):
        data = self.output.encode('utf-8')
        required = 20_000_000 + ((len(data) + 4095) // 4096) * 4096 + 8192
        path = self.directory / 'boundary.json'
        original_open = Path.open
        def opened(target, mode='r', *args, **kwargs):
            if any(flag in mode for flag in 'wax+'):
                raise AssertionError('denied report opened a writable file')
            return original_open(target, mode, *args, **kwargs)
        with patch.object(storage.shutil, 'disk_usage', return_value=SimpleNamespace(free=required - 1)), \
                patch.object(Path, 'open', opened):
            code, stdout, stderr = self.main('--out', str(path))
        receipt = json.loads(stdout)
        self.assertEqual((code, stderr), (1, ''))
        self.assertEqual((receipt['status'], receipt['audit_status'], receipt['report_saved']), ('INCOMPLETE', 'PASS', False))
        self.assertFalse(receipt['dependent_work_started'])
        decision, = receipt['qa_deferred']
        self.assertEqual(decision['required_free_bytes'], required)
        self.assertEqual(decision['payload_bytes'], len(data))
        self.assertFalse(path.exists()); self.assertEqual(list(self.directory.glob('*.tmp')), [])
        with patch.object(storage.shutil, 'disk_usage', return_value=SimpleNamespace(free=required)):
            receipt, code = qa.save_legacy_report(path, data, 'PASS')
        self.assertEqual((receipt['status'], code), ('SAVED', 0))
        self.assertEqual(path.read_bytes(), data)

    def test_explicit_environment_and_standard_symlink_policy_precedence(self):
        explicit = self.config('explicit.json', 123)
        inherited = self.config('inherited.json', 456)
        standard = self.config('standard.json', 789)
        config_directory = self.directory / 'config' / 'prism'; config_directory.mkdir(parents=True)
        (config_directory / 'operations.json').symlink_to(standard)
        with patch.dict(os.environ, {'XDG_CONFIG_HOME': str(config_directory.parent),
                                   'PRISM_OPERATIONS_CONFIG': str(inherited)}):
            receipt, _ = qa.save_legacy_report(self.directory / 'explicit-out.json', self.output.encode(), 'PASS', explicit)
            self.assertEqual(receipt['qa_storage_admission']['reserve_bytes'], 123)
            self.assertEqual(receipt['config_path'], str(explicit))
            receipt, _ = qa.save_legacy_report(self.directory / 'env-out.json', self.output.encode(), 'PASS')
            self.assertEqual(receipt['qa_storage_admission']['reserve_bytes'], 456)
            with patch.dict(os.environ, {'PRISM_OPERATIONS_CONFIG': ''}):
                receipt, _ = qa.save_legacy_report(self.directory / 'standard-out.json', self.output.encode(), 'PASS')
            self.assertEqual(receipt['qa_storage_admission']['reserve_bytes'], 789)
            self.assertEqual(receipt['config_path'], str(standard))
        # Explicit selection also beats an inherited selected file that is absent.
        with patch.dict(os.environ, {'PRISM_OPERATIONS_CONFIG': str(self.directory / 'missing-config')}):
            receipt, _ = qa.save_legacy_report(self.directory / 'override-out.json', self.output.encode(), 'PASS', explicit)
        self.assertEqual(receipt['qa_storage_admission']['reserve_bytes'], 123)

    def test_existing_and_dangling_targets_precede_bad_input_and_config(self):
        for name, link in [('existing.json', False), ('dangling.json', True)]:
            path = self.directory / name
            if link: path.symlink_to(self.directory / 'missing-original')
            else: path.write_bytes(b'SYNTHETIC retained original')
            with patch.object(qa, 'read', Mock(side_effect=AssertionError('input read'))), \
                    patch.object(storage_policy, 'load_storage_policy', Mock(side_effect=AssertionError('policy loaded'))), \
                    patch.object(storage.shutil, 'disk_usage', Mock(side_effect=AssertionError('space probed'))):
                code, stdout, stderr = self.main('--out', str(path), '--config', '/SYNTHETIC/missing-config')
            self.assertEqual((code, stdout), (2, '')); self.assertIn('FileExistsError', stderr)
            if link: self.assertTrue(path.is_symlink()); self.assertFalse(path.exists())
            else: self.assertEqual(path.read_bytes(), b'SYNTHETIC retained original')
        self.assertEqual(list(self.directory.glob('*.tmp')), [])

    def test_bad_parent_and_empty_out_are_rejected_without_input_or_mkdir(self):
        bad_parent = self.directory / 'parent-file'; bad_parent.write_bytes(b'SYNTHETIC file')
        missing_parent = self.directory / 'missing-parent'
        for output in [str(missing_parent / 'report.json'), str(bad_parent / 'report.json'), '']:
            with patch.object(qa, 'read', Mock(side_effect=AssertionError('input read'))), \
                    patch.object(storage_policy, 'load_storage_policy', Mock(side_effect=AssertionError('policy loaded'))):
                code, stdout, stderr = self.main('--out', output)
            self.assertEqual((code, stdout), (2, '')); self.assertIn('ValueError', stderr)
        self.assertFalse(missing_parent.exists()); self.assertEqual(bad_parent.read_bytes(), b'SYNTHETIC file')

    def test_invalid_config_is_ordinary_without_report_or_output(self):
        path = self.directory / 'never-written.json'
        code, stdout, stderr = self.main('--out', str(path), '--config', '/SYNTHETIC/missing-config')
        self.assertEqual((code, stdout), (2, '')); self.assertIn('FileNotFoundError', stderr)
        self.assertFalse(path.exists()); self.assertEqual(list(self.directory.glob('*.tmp')), [])

    def test_enospc_before_and_after_link_preserves_flags_and_partials(self):
        for stage in ['before-link', 'after-link']:
            path = self.directory / (stage + '.json')
            if stage == 'before-link':
                failure = patch.object(os, 'fsync', side_effect=OSError(errno.ENOSPC, 'SYNTHETIC full'))
            else:
                original_unlink = Path.unlink
                def unlink(target, *args, **kwargs):
                    if target.suffix == '.tmp': raise OSError(errno.ENOSPC, 'SYNTHETIC after link')
                    return original_unlink(target, *args, **kwargs)
                failure = patch.object(Path, 'unlink', unlink)
            with failure:
                code, stdout, stderr = self.main('--out', str(path))
            receipt = json.loads(stdout); decision, = receipt['qa_deferred']
            self.assertEqual((code, stderr), (1, '')); self.assertFalse(receipt['report_saved'])
            self.assertTrue(decision['storage_exhausted']); self.assertTrue(decision['partial_files_retained'])
            self.assertEqual(decision['target_committed'], stage == 'after-link')
            self.assertEqual(path.exists(), stage == 'after-link')
            self.assertEqual(Path(decision['temporary_path']).read_bytes(), self.output.encode('utf-8'))
            if path.exists(): self.assertEqual(path.read_bytes(), self.output.encode('utf-8'))

    def test_failed_audit_plus_capacity_keeps_exit_two(self):
        self.discussion['completed_at'] = self.card['off_at']
        (self.directory / 'roundtable.json').write_text(json.dumps(self.discussion), encoding='utf-8')
        with patch.object(storage.shutil, 'disk_usage', return_value=SimpleNamespace(free=0)):
            code, stdout, stderr = self.main('--out', str(self.directory / 'failed-deferred.json'))
        receipt = json.loads(stdout)
        self.assertEqual((code, stderr), (2, ''))
        self.assertEqual((receipt['status'], receipt['audit_status']), ('INCOMPLETE', 'FAIL'))
        self.assertFalse(receipt['report_saved'])

    def test_unsaved_or_wrong_bytes_cannot_print_a_success_report(self):
        for name, saved in [('unsaved', False), ('wrong-bytes', True)]:
            path = self.directory / (name + '.json')
            def fake_writer(target, data, **kwargs):
                if saved: Path(target).write_bytes(b'SYNTHETIC wrong bytes retained')
                return {'json_saved': saved, 'mutable_target_replace': False}
            with patch.object(storage, 'write_paper_json_bytes', side_effect=fake_writer):
                code, stdout, stderr = self.main('--out', str(path))
            self.assertEqual((code, stdout), (2, '')); self.assertIn('save was not verified', stderr)
            if saved: self.assertEqual(path.read_bytes(), b'SYNTHETIC wrong bytes retained')
            else: self.assertFalse(path.exists())

    def test_stdout_only_and_saved_readonly_ignore_inherited_invalid_config(self):
        saved_report = {'schema': 'prism.saved_roundtable_qa/v1', 'status': 'VERIFIED_SAVED_CONTRACT',
                        'release_status': 'UNVERIFIED'}
        with patch.dict(os.environ, {'PRISM_OPERATIONS_CONFIG': '/SYNTHETIC/missing-config'}), \
                patch.object(qa, 'save_legacy_report', Mock(side_effect=AssertionError('writer invoked'))), \
                patch.object(storage_policy, 'load_storage_policy', Mock(side_effect=AssertionError('policy loaded'))):
            code, stdout, stderr = self.main()
            self.assertEqual((code, stdout, stderr), (0, self.output, ''))
            with patch.object(qa, 'audit_saved', return_value=saved_report):
                code, stdout, stderr = self.main(inputs=['--history', '/SYNTHETIC/history', '--race', 'SYNTHETIC'])
            self.assertEqual((code, stderr), (0, '')); self.assertEqual(json.loads(stdout), saved_report)

    def test_explicit_unused_or_current_config_rejected_without_reads(self):
        with patch.object(qa, 'read', Mock(side_effect=AssertionError('input read'))), \
                patch.object(qa, 'audit_saved', Mock(side_effect=AssertionError('saved originals read'))):
            code, stdout, _ = self.main('--config', '/SYNTHETIC/config')
            self.assertEqual((code, stdout), (2, ''))
            code, stdout, _ = self.main(inputs=['--history', '/SYNTHETIC/history', '--race', 'SYNTHETIC',
                                                '--config', '/SYNTHETIC/config'])
            self.assertEqual((code, stdout), (2, ''))

    def test_direct_cli_without_pythonpath_normal_and_no_site(self):
        env = {**os.environ, 'PYTHONPATH': '', 'PRISM_OPERATIONS_CONFIG': ''}
        env.pop('PYTHONDONTWRITEBYTECODE', None)
        for label, flags in [('normal', []), ('no-site', ['-S'])]:
            path = self.directory / (label + '.json')
            result = subprocess.run([sys.executable, *flags, str(ROOT / 'scripts' / 'qa_roundtable.py'),
                                     *self.inputs, '--out', str(path)], env=env, capture_output=True, timeout=20)
            self.assertEqual((result.returncode, result.stderr), (0, b''))
            self.assertEqual(result.stdout, self.output.encode('utf-8'))
            self.assertEqual(path.read_bytes(), result.stdout)
        self.assertEqual(list(self.directory.glob('*.tmp')), [])

    def test_successful_fail_report_keeps_legacy_verdict(self):
        self.discussion['completed_at'] = self.card['off_at']
        (self.directory / 'roundtable.json').write_text(json.dumps(self.discussion), encoding='utf-8')
        path = self.directory / 'saved-failed-qa.json'
        code, stdout, stderr = self.main('--out', str(path))
        self.assertEqual((code, stderr), (2, '')); self.assertEqual(json.loads(stdout)['status'], 'FAIL')
        self.assertEqual(json.loads(stdout)['failures'], ['NOT_VERIFIED_PRE_RACE'])
        self.assertEqual(path.read_bytes(), stdout.encode('utf-8'))

    def test_target_created_after_initial_precheck_is_retained(self):
        path = self.directory / 'raced-target.json'
        original_audit = qa.audit
        def raced_audit(*args):
            result = original_audit(*args); path.write_bytes(b'SYNTHETIC raced original'); return result
        with patch.object(qa, 'audit', side_effect=raced_audit), \
                patch.object(storage_policy, 'load_storage_policy', Mock(side_effect=AssertionError('policy loaded'))):
            code, stdout, stderr = self.main('--out', str(path))
        self.assertEqual((code, stdout), (2, '')); self.assertIn('FileExistsError', stderr)
        self.assertEqual(path.read_bytes(), b'SYNTHETIC raced original')
        self.assertEqual(list(self.directory.glob('*.tmp')), [])


if __name__ == '__main__':
    unittest.main()
