from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from zipfile import ZipFile, ZIP_DEFLATED

from prism_records.checkpoint import create_checkpoint, restore_checkpoint


class OperationalCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.history = self.root / 'originals'; self.history.mkdir()
        self.forecast = b'{"saved_at":"2026-11-29T21:30:00+09:00","race_id":"FIXTURE"}\n'
        (self.history / 'v2.json').write_bytes(self.forecast)
        self.archive = self.root / 'checkpoint.zip'

    def tearDown(self):
        self.tmp.cleanup()

    def test_restore_preserves_bytes_times_and_is_idempotent(self):
        receipt = create_checkpoint({'history': self.history}, self.archive)
        restored = self.root / 'restored'
        result = restore_checkpoint(self.archive, restored, expected_sha256=receipt['sha256'])
        self.assertEqual((restored / 'history/v2.json').read_bytes(), self.forecast)
        self.assertEqual(result['new_files'], 1)
        self.assertFalse(result['original_forecast_timestamps_modified'])
        self.assertEqual(restore_checkpoint(self.archive, restored, expected_sha256=receipt['sha256'])['new_files'], 0)
        with self.assertRaises(FileExistsError):
            create_checkpoint({'history': self.history}, self.archive)

    def test_conflict_is_detected_before_any_original_is_replaced(self):
        receipt = create_checkpoint({'history': self.history}, self.archive)
        restored = self.root / 'restored/history'; restored.mkdir(parents=True)
        (restored / 'v2.json').write_bytes(b'other original')
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            restore_checkpoint(self.archive, restored.parent, expected_sha256=receipt['sha256'])
        self.assertEqual((restored / 'v2.json').read_bytes(), b'other original')

    def test_wrong_archive_or_tampered_member_is_rejected(self):
        receipt = create_checkpoint({'history': self.history}, self.archive)
        with self.assertRaisesRegex(ValueError, 'archive hash'):
            restore_checkpoint(self.archive, self.root / 'x', expected_sha256='0' * 64)
        changed = self.root / 'changed.zip'
        with ZipFile(self.archive) as source, ZipFile(changed, 'w', compression=ZIP_DEFLATED) as out:
            for name in source.namelist():
                out.writestr(name, b'changed' if name.endswith('v2.json') else source.read(name))
        with self.assertRaisesRegex(ValueError, 'content hash'):
            restore_checkpoint(changed, self.root / 'x', expected_sha256=sha256(changed.read_bytes()).hexdigest())
        self.assertFalse((self.root / 'x').exists())

    def test_sqlite_backup_copies_committed_wal_data_with_explicit_derived_status(self):
        db = sqlite3.connect(self.history / 'learning.sqlite')
        try:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE reflections (id INTEGER PRIMARY KEY, note TEXT)')
            db.execute("INSERT INTO reflections(note) VALUES ('observed')"); db.commit()
            receipt = create_checkpoint({'history': self.history}, self.archive)
        finally:
            db.close()
        with ZipFile(self.archive) as package:
            manifest = json.loads(package.read('manifest.json'))
            row = next(r for r in manifest['files'] if r['path'].endswith('learning.sqlite'))
            self.assertEqual(row['copy_kind'], 'DERIVED_CONSISTENT_SQLITE_BACKUP')
            self.assertFalse(any(r['path'].endswith('-wal') for r in manifest['files']))
        restore_checkpoint(self.archive, self.root / 'restored', expected_sha256=receipt['sha256'])
        db = sqlite3.connect(self.root / 'restored/history/learning.sqlite')
        try:
            self.assertEqual(db.execute('SELECT note FROM reflections').fetchall(), [('observed',)])
        finally:
            db.close()
