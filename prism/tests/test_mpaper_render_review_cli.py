"""Synthetic, non-rendering regressions for the isolated comparison CLI."""
import argparse
import builtins
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock
import warnings
import zipfile

RENDERER = Path(__file__).resolve().parents[1] / 'scripts/mpaper_render_review_20261230.py'


def load_renderer():
    spec = importlib.util.spec_from_file_location('mpaper_comparison_cli_under_test', RENDERER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ComparisonCliTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.config = self.root / 'config.json'
        palette = {k: [0, 0, 0, 100] for k in ['black', 'white', 'red', 'teal', 'rule']}
        colors = {'bg': [0, 0, 0, 0], 'fg': [0, 0, 0, 100]}
        config = {'schema_version': '1.4', 'color_space': {'model': 'CMYK', 'palette': palette},
                  'racecard': {'front_recent_runs': 1, 'detail_recent_runs': 5,
                               'frame_colors': {str(n): colors for n in range(1, 9)},
                               'finish_colors': {str(n): colors for n in [1, 2, 3, 'other']}}}
        self.config.write_text(json.dumps(config), encoding='utf-8')
        self.document = {'card': {'horses': [
            {'number': n, 'frame': min(8, (n+1)//2), 'name': f'Synthetic horse {n}',
             'sex': '牡', 'jockey': 'Synthetic rider', 'age': 3, 'weight': 56,
             'pedigree': {}, 'past_runs': []} for n in range(1, 16)]}}
        self.input = self.root / 'input.json'
        self.input.write_text(json.dumps(self.document), encoding='utf-8')
        self.output = self.root / 'new-output'
        self.module = load_renderer()

    def invoke(self, extra=(), *, json_input=True, validate=True):
        args = ['--config', str(self.config), '--output-dir', str(self.output)]
        if json_input:
            args += ['--input-json', str(self.input)]
        if validate:
            args += ['--validate-only']
        args += list(extra)
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            try:
                status = self.module.main(args)
            except SystemExit as error:
                status = error.code
        return status, stdout.getvalue(), stderr.getvalue()

    def test_import_needs_no_cwd_inputs_pillow_or_output(self):
        old_cwd = Path.cwd()
        self.addCleanup(os.chdir, old_cwd)
        os.chdir(self.root)
        actual_import = builtins.__import__
        def guarded_import(name, *args, **kwargs):
            if name == 'PIL' or name.startswith('PIL.'):
                raise AssertionError('Import must not require drawing dependencies')
            return actual_import(name, *args, **kwargs)
        before = sorted(p.name for p in self.root.iterdir())
        with mock.patch('builtins.__import__', side_effect=guarded_import), \
             mock.patch.object(Path, 'open', side_effect=AssertionError('No input opens on import')):
            load_renderer()
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), before)

    def test_json_validation_preserves_inputs_and_creates_nothing(self):
        before = {p.name: p.read_bytes() for p in [self.config, self.input]}
        with mock.patch.object(self.module, 'assess_render_startup', side_effect=AssertionError('No probe')), \
             mock.patch.object(self.module, '_render_review', side_effect=AssertionError('No render')):
            status, text, _ = self.invoke()
        self.assertEqual(status, 0)
        report = json.loads(text)
        self.assertEqual(report['status'], 'VALIDATED_INPUT_ONLY')
        self.assertFalse(report['rendered'])
        self.assertFalse(report['formal_publication'])
        self.assertEqual(report['input_SHA256'], hashlib.sha256(before[self.input.name]).hexdigest())
        self.assertFalse(self.output.exists())
        self.assertEqual({p.name: p.read_bytes() for p in [self.config, self.input]}, before)

    def test_explicit_zip_member_validates_without_extraction(self):
        archive = self.root / 'synthetic.zip'
        with zipfile.ZipFile(archive, 'w') as target:
            target.writestr('fixture/input.json', self.input.read_bytes())
        status, text, _ = self.invoke(['--input-zip', str(archive), '--member', 'fixture/input.json'], json_input=False)
        self.assertEqual(status, 0)
        self.assertEqual(json.loads(text)['input_member'], 'fixture/input.json')
        self.assertFalse((self.root / 'fixture').exists())
        self.assertFalse(self.output.exists())

    def test_zip_without_member_is_rejected(self):
        status, _, _ = self.invoke(['--input-zip', str(self.root/'missing.zip')], json_input=False)
        self.assertEqual(status, 2)
        self.assertFalse(self.output.exists())

    def test_duplicate_zip_members_are_rejected(self):
        archive = self.root / 'duplicate.zip'
        with warnings.catch_warnings(), zipfile.ZipFile(archive, 'w') as target:
            warnings.simplefilter('ignore', UserWarning)
            for _ in range(2):
                target.writestr('input.json', self.input.read_bytes())
        status, _, _ = self.invoke(['--input-zip', str(archive), '--member', 'input.json'], json_input=False)
        self.assertEqual(status, 2)
        self.assertFalse(self.output.exists())

    def test_unsafe_zip_member_is_rejected(self):
        status, _, _ = self.invoke(['--input-zip', str(self.root/'missing.zip'), '--member', '../input.json'], json_input=False)
        self.assertEqual(status, 2)
        self.assertFalse(self.output.exists())

    def test_existing_output_directory_is_preserved(self):
        self.output.mkdir()
        original = self.output / 'original.pdf'
        original.write_bytes(b'synthetic existing original')
        status, _, _ = self.invoke()
        self.assertEqual(status, 2)
        self.assertEqual(original.read_bytes(), b'synthetic existing original')
        self.assertEqual(list(self.output.iterdir()), [original])

    def test_dangling_output_symlink_is_preserved(self):
        target = self.root / 'absent-target'
        self.output.symlink_to(target, target_is_directory=True)
        status, _, _ = self.invoke()
        self.assertEqual(status, 2)
        self.assertTrue(self.output.is_symlink())
        self.assertFalse(target.exists())

    def test_duplicate_horse_numbers_are_rejected(self):
        self.document['card']['horses'][-1]['number'] = 1
        self.input.write_text(json.dumps(self.document))
        status, _, _ = self.invoke()
        self.assertEqual(status, 2)
        self.assertFalse(self.output.exists())

    def test_ambiguous_json_and_nonfinite_numbers_are_rejected(self):
        for text in ['{"card": {}, "card": {}}', '{"card": NaN}']:
            with self.subTest(text=text):
                self.input.write_text(text)
                status, _, _ = self.invoke()
                self.assertEqual(status, 2)
                self.assertFalse(self.output.exists())

    def test_run_counts_require_integers_not_float_or_bool(self):
        for front, detail in [(1.0, 5), (1, 5.0), (True, 5)]:
            with self.subTest(front=front, detail=detail):
                config = json.loads(self.config.read_text())
                config['racecard']['front_recent_runs'] = front
                config['racecard']['detail_recent_runs'] = detail
                self.config.write_text(json.dumps(config))
                status, _, _ = self.invoke()
                self.assertEqual(status, 2)
                self.assertFalse(self.output.exists())

    def test_bad_palette_is_rejected(self):
        config = json.loads(self.config.read_text())
        config['color_space']['palette']['black'] = [0, 0, 0, 101]
        self.config.write_text(json.dumps(config))
        status, _, _ = self.invoke()
        self.assertEqual(status, 2)
        self.assertFalse(self.output.exists())

    def test_storage_hold_precedes_mkdir_and_render(self):
        usage = shutil._ntuple_diskusage(total=100_000_000, used=78_000_001, free=21_999_999)
        with mock.patch.object(self.module.shutil, 'disk_usage', return_value=usage), \
             mock.patch.object(self.module, '_render_review', side_effect=AssertionError('No render')):
            status, text, _ = self.invoke(validate=False)
        self.assertEqual(status, 1)
        report = json.loads(text)
        self.assertEqual(report['status'], 'DEFERRED_INSUFFICIENT_STORAGE')
        self.assertEqual(report['storage_admission']['required_free_bytes'], 22_000_000)
        self.assertFalse(report['storage_admission']['space_reserved'])
        self.assertFalse(self.output.exists())

    def test_exact_storage_threshold_is_only_an_estimate(self):
        usage = shutil._ntuple_diskusage(total=100_000_000, used=78_000_000, free=22_000_000)
        with mock.patch.object(self.module.shutil, 'disk_usage', return_value=usage):
            result = self.module.assess_render_startup(self.output)
        self.assertTrue(result['admitted'])
        self.assertFalse(result['success_guaranteed'])
        self.assertFalse(self.output.exists())

    def test_explicit_output_is_required(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            self.module.main(['--config', str(self.config), '--input-json', str(self.input), '--validate-only'])
        self.assertEqual(raised.exception.code, 2)

    def test_inputs_are_mutually_exclusive(self):
        status, _, _ = self.invoke(['--input-zip', 'another.zip'])
        self.assertEqual(status, 2)
        self.assertFalse(self.output.exists())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--renderer', type=Path, default=RENDERER)
    known, remaining = parser.parse_known_args()
    RENDERER = known.renderer.resolve()
    unittest.main(argv=[sys.argv[0], *remaining])
