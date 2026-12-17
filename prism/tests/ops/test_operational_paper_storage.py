"""SYNTHETIC startup I/O checks; no actual newspaper view/publication."""
from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))
from prism_ops import paper
from prism_paper import storage

_spec = importlib.util.spec_from_file_location('operational_storage_SYNTHETIC_fixture',
                                              Path(__file__).with_name('test_operational_paper.py'))
_fixture_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_fixture_module)


class ReachedRenderer(RuntimeError):
    pass


class OperationalPaperStorageTests(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory(prefix='prism-operational-SYNTHETIC-', dir='/dev/shm')
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)
        self.env = patch.dict(os.environ, {'XDG_CONFIG_HOME': str(self.root / 'xdg')})
        self.env.start(); self.addCleanup(self.env.stop)
        self.saved_config = os.environ.pop('PRISM_OPERATIONS_CONFIG', None)
        self.addCleanup(self.restore_config)
        self.space = patch.object(storage.shutil, 'disk_usage', return_value=SimpleNamespace(free=21_999_999))
        self.disk = self.space.start(); self.addCleanup(self.space.stop)
        self.bundle = _fixture_module.paper_fixture()

    def restore_config(self):
        if self.saved_config is None:
            os.environ.pop('PRISM_OPERATIONS_CONFIG', None)
        else:
            os.environ['PRISM_OPERATIONS_CONFIG'] = self.saved_config

    def config(self, name, reserve, **extra):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'schema': 'prism.operations_config/v1',
                                    'storage_policy': {'reserve_bytes': reserve, **extra}}))
        return path

    def policy(self, **changes):
        return {'schema': 'prism.storage_policy/v1', 'reserve_bytes': 20_000_000,
                'new_forecast_bytes': 20_000_000, 'config_path': None,
                'policy_source': 'defaults', **changes}

    def child(self, policy=None, *, stdout=None, stderr='', code=0):
        return SimpleNamespace(returncode=code, stderr=stderr,
                               stdout=json.dumps(policy or self.policy()) if stdout is None else stdout)

    def assert_denied_without_work(self, target, *, config=None):
        with patch.object(paper, 'render_operational_html', side_effect=AssertionError('HTML before admission')) as html, \
                patch.object(Path, 'mkdir', side_effect=AssertionError('mkdir before admission')) as mkdir:
            with self.assertRaises(storage.PaperStorageAdmissionError) as caught:
                paper.render_operational_paper(self.bundle, target, config=config)
        html.assert_not_called(); mkdir.assert_not_called()
        return caught.exception.decision

    def test_default22M_boundary_stops_before_html_optional_dependencies_or_mkdir(self):
        target = self.root / 'absent' / 'paper'
        imported = __import__
        def no_optional(name, *args, **kwargs):
            if name.startswith(('playwright', 'fitz')):
                raise AssertionError('optional dependency imported before admission')
            return imported(name, *args, **kwargs)
        with patch('builtins.__import__', side_effect=no_optional):
            decision = self.assert_denied_without_work(target)
        self.assertFalse(target.parent.exists())
        self.assertEqual(decision['free_bytes'], 21_999_999)
        self.assertEqual(decision['required_free_bytes'], 22_000_000)
        self.assertEqual(decision['reserve_bytes'], 20_000_000)
        self.assertEqual(decision['working_allowance_bytes'], 2_000_000)
        self.assertEqual(decision['stage'], 'publication_startup')
        self.assertFalse(decision['admitted']); self.assertFalse(decision['space_reserved'])
        self.assertFalse(decision['success_guaranteed'])
        self.assertFalse(decision['html_render_started']); self.assertFalse(decision['browser_started'])
        self.assertFalse(decision['artifact_writes_started'])

    def test_exact22M_boundary_reaches_unchanged_renderer_before_mkdir(self):
        self.disk.return_value.free = 22_000_000
        target = self.root / 'paper'
        with patch.object(paper, 'render_operational_html', side_effect=ReachedRenderer) as html, \
                patch.object(Path, 'mkdir', side_effect=AssertionError('sentinel should stop before mkdir')):
            with self.assertRaises(ReachedRenderer):
                paper.render_operational_paper(self.bundle, target, 'pre-v1')
        html.assert_called_once_with(self.bundle, version='pre-v1')
        self.assertFalse(target.exists())

    def test_probe_is_existing_destination_ancestor_not_cwd(self):
        target = self.root / 'first' / 'second' / 'paper'
        decision = self.assert_denied_without_work(target)
        self.disk.assert_called_once_with(self.root)
        self.assertEqual(decision['probe_directory'], str(self.root))
        self.assertFalse((self.root / 'first').exists())

    def test_explicit_beats_environment_and_standard_config(self):
        explicit = self.config('explicit.json', 31_000_000)
        inherited = self.config('environment.json', 32_000_000)
        standard_real = self.config('private-standard.json', 33_000_000)
        standard = self.root / 'xdg/prism/operations.json'
        standard.parent.mkdir(parents=True); standard.symlink_to(standard_real)
        os.environ['PRISM_OPERATIONS_CONFIG'] = str(inherited)
        decision = self.assert_denied_without_work(self.root / 'a', config=explicit)
        self.assertEqual(decision['reserve_bytes'], 31_000_000)
        self.assertEqual(decision['required_free_bytes'], 33_000_000)
        self.assertEqual(decision['config_path'], str(explicit))
        decision = self.assert_denied_without_work(self.root / 'b')
        self.assertEqual(decision['reserve_bytes'], 32_000_000)
        self.assertEqual(decision['config_path'], str(inherited))
        del os.environ['PRISM_OPERATIONS_CONFIG']
        decision = self.assert_denied_without_work(self.root / 'c')
        self.assertEqual(decision['reserve_bytes'], 33_000_000)
        self.assertEqual(decision['config_path'], str(standard_real))

    def test_selected_missing_or_malformed_configuration_fails_before_probe_and_output(self):
        malformed = self.root / 'malformed.json'; malformed.write_text('{')
        for selected in (self.root / 'missing.json', malformed):
            with self.subTest(selected=selected), patch.object(paper, 'render_operational_html') as html:
                with self.assertRaisesRegex(ValueError, 'policy helper failed'):
                    paper.render_operational_paper(self.bundle, self.root / 'paper', config=selected)
                html.assert_not_called(); self.disk.assert_not_called()
        self.assertFalse((self.root / 'paper').exists())
        os.environ['PRISM_OPERATIONS_CONFIG'] = str(self.root / 'missing-env.json')
        with self.assertRaisesRegex(ValueError, 'policy helper failed'):
            paper.render_operational_paper(self.bundle, self.root / 'paper')
        self.disk.assert_not_called()

    def test_invalid_policy_never_relaxes_startup_admission(self):
        for value in (True, -1, 1.5):
            path = self.config('invalid.json', value)
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'policy helper failed'):
                paper.render_operational_paper(self.bundle, self.root / 'paper', config=path)
        self.disk.assert_not_called(); self.assertFalse((self.root / 'paper').exists())

    def test_existing_directory_file_and_dangling_output_precede_bundle_config_and_helper(self):
        directory = self.root / 'old-paper'; directory.mkdir()
        retained = directory / 'manifest.json'; retained.write_bytes(b'SYNTHETIC retained manifest')
        regular = self.root / 'old-file'; regular.write_bytes(b'SYNTHETIC retained bytes')
        dangling = self.root / 'dangling'; dangling.symlink_to(self.root / 'missing-target')
        before = retained.read_bytes(), regular.read_bytes()
        with patch.object(paper, '_load_operations_storage_policy', side_effect=AssertionError('policy before old output')):
            for output in (directory, regular, dangling):
                with self.subTest(output=output), self.assertRaises(FileExistsError):
                    paper.render_operational_paper(None, output, version='bad/version', config=self.root / 'absent')
        self.assertEqual(before, (retained.read_bytes(), regular.read_bytes()))
        self.assertTrue(dangling.is_symlink()); self.assertFalse((self.root / 'missing-target').exists())

    def test_empty_out_and_bad_or_dangling_ancestor_precede_policy(self):
        regular = self.root / 'ancestor'; regular.write_text('SYNTHETIC')
        dangling = self.root / 'dangling-parent'; dangling.symlink_to(self.root / 'absent-parent')
        with patch.object(paper, '_load_operations_storage_policy', side_effect=AssertionError('policy before invalidout')):
            for output in ('', regular / 'paper', dangling / 'paper'):
                with self.subTest(output=output), self.assertRaises(ValueError):
                    paper.render_operational_paper(None, output, config=self.root / 'missing')
        self.assertFalse((self.root / 'absent-parent').exists())

    def test_safe_version_check_remains_before_policy_or_mkdir(self):
        with patch.object(paper, '_load_operations_storage_policy', side_effect=AssertionError('policy before invalidversion')):
            with self.assertRaisesRegex(ValueError, 'safe publication version'):
                paper.render_operational_paper(self.bundle, self.root / 'paper', '../bad')
        self.assertFalse((self.root / 'paper').exists())

    def test_helper_missing_is_not_silently_default_policy(self):
        with patch.object(paper, '_STORAGE_POLICY_HELPER', self.root / 'absent-helper.py'), \
                patch.object(paper.subprocess, 'run', side_effect=AssertionError('missing helper launched')):
            with self.assertRaisesRegex(ValueError, 'helper is unavailable'):
                paper.render_operational_paper(self.bundle, self.root / 'paper')
        self.disk.assert_not_called(); self.assertFalse((self.root / 'paper').exists())

    def test_library_does_not_mutate_parent_import_path_or_module_aliases(self):
        path_before = list(sys.path)
        runtime_before = sys.modules.get('operations_runtime')
        policy_before = sys.modules.get('storage_policy')
        policy = paper._load_operations_storage_policy()
        self.assertEqual(policy['reserve_bytes'], 20_000_000)
        self.assertEqual(sys.path, path_before)
        self.assertIs(sys.modules.get('operations_runtime'), runtime_before)
        self.assertIs(sys.modules.get('storage_policy'), policy_before)

    def test_child_uses_fixed_helper_current_python_B_and_disabled_bytecode(self):
        with patch.object(paper.subprocess, 'run', return_value=self.child()) as run:
            decision = self.assert_denied_without_work(self.root / 'paper')
        args, kwargs = run.call_args
        self.assertEqual(args[0], [sys.executable, '-B', '-S', str(paper._STORAGE_POLICY_HELPER), '--stdout-policy'])
        self.assertEqual(kwargs['env']['PYTHONDONTWRITEBYTECODE'], '1')
        self.assertTrue(kwargs['capture_output']); self.assertTrue(kwargs['text'])
        self.assertFalse(kwargs['check']); self.assertEqual(kwargs['timeout'], 30)
        self.assertEqual(decision['policy_source'], 'defaults')

    def test_nonzero_stderr_timeout_and_oserror_child_fail_closed(self):
        for child in (self.child(code=2), self.child(stderr='unexpected warning')):
            with self.subTest(child=child), patch.object(paper.subprocess, 'run', return_value=child):
                with self.assertRaisesRegex(ValueError, 'helper failed'):
                    paper.render_operational_paper(self.bundle, self.root / 'paper')
        for error in (OSError('SYNTHETIC unavailable'), subprocess.TimeoutExpired('SYNTHETIC', 30)):
            with self.subTest(error=error), patch.object(paper.subprocess, 'run', side_effect=error):
                with self.assertRaisesRegex(ValueError, 'could not run'):
                    paper.render_operational_paper(self.bundle, self.root / 'paper')
        self.disk.assert_not_called(); self.assertFalse((self.root / 'paper').exists())

    def test_malformed_empty_scalar_and_duplicate_child_JSON_fail_closed(self):
        bad = ('', 'not JSON', 'null', '[]', '1', '{"schema":"a","schema":"b"}')
        for value in bad:
            with self.subTest(value=value), patch.object(paper.subprocess, 'run', return_value=self.child(stdout=value)):
                with self.assertRaises(ValueError):
                    paper.render_operational_paper(self.bundle, self.root / 'paper')
        self.disk.assert_not_called(); self.assertFalse((self.root / 'paper').exists())

    def test_forged_contract_and_integer_policy_types_fail_closed(self):
        changes = ({'schema': 'wrong'}, {'extra': 1}, {'reserve_bytes': True}, {'reserve_bytes': -1},
                   {'reserve_bytes': 1.5}, {'new_forecast_bytes': False}, {'new_forecast_bytes': -1})
        for change in changes:
            with self.subTest(change=change), patch.object(paper.subprocess, 'run', return_value=self.child(self.policy(**change))):
                with self.assertRaisesRegex(ValueError, 'response contract'):
                    paper.render_operational_paper(self.bundle, self.root / 'paper')
        missing = self.policy(); del missing['reserve_bytes']
        with patch.object(paper.subprocess, 'run', return_value=self.child(missing)), self.assertRaises(ValueError):
            paper.render_operational_paper(self.bundle, self.root / 'paper')
        self.disk.assert_not_called()

    def test_forged_source_and_config_path_contract_fail_closed(self):
        changes = ({'policy_source': 'other'}, {'config_path': '/invented'},
                   {'policy_source': 'operations_config'},
                   {'policy_source': 'operations_config', 'config_path': 'relative.json'},
                   {'policy_source': 'operations_config', 'config_path': ''})
        for change in changes:
            with self.subTest(change=change), patch.object(paper.subprocess, 'run', return_value=self.child(self.policy(**change))):
                with self.assertRaises(ValueError):
                    paper.render_operational_paper(self.bundle, self.root / 'paper')
        self.disk.assert_not_called()

    def test_selected_config_identity_mismatch_rejected(self):
        config = self.config('selected.json', 20_000_000)
        forged = self.policy(policy_source='operations_config', config_path=str(self.root / 'other.json'))
        with patch.object(paper.subprocess, 'run', return_value=self.child(forged)), self.assertRaisesRegex(ValueError, 'selected config mismatch'):
            paper.render_operational_paper(self.bundle, self.root / 'paper', config=config)
        os.environ['PRISM_OPERATIONS_CONFIG'] = str(config)
        with patch.object(paper.subprocess, 'run', return_value=self.child()), self.assertRaisesRegex(ValueError, 'selected config mismatch'):
            paper.render_operational_paper(self.bundle, self.root / 'paper')
        self.disk.assert_not_called()

    def test_standard_symlink_identity_cannot_be_replaced_by_defaults_or_other_config(self):
        real = self.config('private-standard.json', 35_000_000)
        standard = self.root / 'xdg/prism/operations.json'
        standard.parent.mkdir(parents=True); standard.symlink_to(real)
        for policy in (self.policy(reserve_bytes=0),
                       self.policy(policy_source='operations_config', config_path=str(self.root / 'other.json'))):
            with self.subTest(policy=policy), patch.object(paper.subprocess, 'run', return_value=self.child(policy)):
                with self.assertRaisesRegex(ValueError, 'selected config mismatch'):
                    paper.render_operational_paper(self.bundle, self.root / 'paper')
        self.disk.assert_not_called(); self.assertFalse((self.root / 'paper').exists())

    def test_new_config_argument_is_keyword_only_and_empty_rejected(self):
        with self.assertRaises(TypeError):
            paper.render_operational_paper(self.bundle, self.root / 'paper', 'pre-v1', self.root / 'config')
        with self.assertRaisesRegex(ValueError, 'nonempty text'):
            paper.render_operational_paper(self.bundle, self.root / 'paper', config='')
        self.disk.assert_not_called()

    def test_policy_CLI_is_readonly_and_no_site_without_environment_makes_no_bytecode(self):
        scripts = self.root / 'copied-public-software'; scripts.mkdir()
        for name in ('storage_policy.py', 'operations_runtime.py'):
            shutil.copyfile(ROOT / 'scripts' / name, scripts / name)
        config = self.config('policy.json', 24_000_000, new_forecast_bytes=25_000_000)
        env = {k: v for k, v in os.environ.items() if k not in ('PYTHONDONTWRITEBYTECODE', 'PYTHONPATH')}
        before = sorted(str(p.relative_to(self.root)) for p in self.root.rglob('*'))
        result = subprocess.run([sys.executable, '-S', str(scripts / 'storage_policy.py'), '--stdout-policy', '--config', str(config)],
                                text=True, capture_output=True, env=env, check=False)
        self.assertEqual(result.returncode, 0, result.stderr); self.assertEqual(result.stderr, '')
        expected = self.policy(reserve_bytes=24_000_000, new_forecast_bytes=25_000_000,
                               policy_source='operations_config', config_path=str(config))
        self.assertEqual(json.loads(result.stdout), expected)
        self.assertEqual(sorted(str(p.relative_to(self.root)) for p in self.root.rglob('*')), before)
        self.assertFalse(list(scripts.rglob('*.pyc')))

    def test_policy_CLI_missing_selected_or_invalid_config_has_no_success_stdout(self):
        malformed = self.root / 'bad.json'; malformed.write_text('{')
        for config in (self.root / 'absent', malformed, self.config('bad-policy.json', True)):
            with self.subTest(config=config):
                child = subprocess.run([sys.executable, '-B', str(paper._STORAGE_POLICY_HELPER), '--stdout-policy', '--config', str(config)],
                                       text=True, capture_output=True, check=False)
                self.assertEqual(child.returncode, 2); self.assertEqual(child.stdout, '')
                self.assertTrue(child.stderr)

    def test_pure_HTML_and_visual_QA_validation_do_not_load_policy_or_probe_space(self):
        with patch.object(paper, '_load_operations_storage_policy', side_effect=AssertionError('read-only helper called')), \
                patch.object(storage.shutil, 'disk_usage', side_effect=AssertionError('read-only probe')):
            html = paper.render_operational_html(self.bundle)
            self.assertIn('人工入力', html)
            with self.assertRaisesRegex(ValueError, 'named reviewer'):
                paper.confirm_visual_qa({}, '', '')

    def test_html_result_and_bundle_are_unchanged_when_startup_admitted(self):
        before = deepcopy(self.bundle)
        expected = paper.render_operational_html(self.bundle, version='pre-v1')
        self.disk.return_value.free = 22_000_000
        def actual_html_then_stop(bundle, *, version):
            self.assertEqual(paper.render_operational_html_original(bundle, version=version), expected)
            raise ReachedRenderer
        with patch.object(paper, 'render_operational_html_original', paper.render_operational_html, create=True), \
                patch.object(paper, 'render_operational_html', side_effect=actual_html_then_stop):
            with self.assertRaises(ReachedRenderer):
                paper.render_operational_paper(self.bundle, self.root / 'paper')
        self.assertEqual(self.bundle, before)
        self.assertFalse((self.root / 'paper').exists())

    def test_admitted_invalid_bundle_still_fails_before_output_creation(self):
        self.disk.return_value.free = 22_000_000
        invalid = deepcopy(self.bundle); invalid['race']['runners'][0]['horse_id'] = None
        with self.assertRaisesRegex(ValueError, 'unambiguous horse identity'):
            paper.render_operational_paper(invalid, self.root / 'paper')
        self.assertFalse((self.root / 'paper').exists())

    def test_output_created_after_admission_is_not_replaced_or_removed(self):
        self.disk.return_value.free = 22_000_000
        target = self.root / 'paper'
        retained = b'SYNTHETIC racing original'
        html = paper.render_operational_html(self.bundle)
        def racing_output(*args, **kwargs):
            target.mkdir(); (target / 'retained-original').write_bytes(retained)
            return html
        with patch.object(paper, 'render_operational_html', side_effect=racing_output):
            with self.assertRaises(FileExistsError):
                paper.render_operational_paper(self.bundle, target)
        self.assertEqual((target / 'retained-original').read_bytes(), retained)
        self.assertEqual([p.name for p in target.iterdir()], ['retained-original'])


if __name__ == '__main__':
    unittest.main()
