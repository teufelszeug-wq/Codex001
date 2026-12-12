"""Portable, hash-checked copies of private operational artifacts.

Forecast bytes are copied unchanged. Active SQLite databases use an explicitly
labelled consistent derived backup; the backup is not an original forecast.
"""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import sqlite3
import stat
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile
from .feedback_context import (_feedback_path, feedback_pool_file,
                               feedback_pool_dependencies)

MAX_BYTES = 128 * 1024 * 1024
MAX_FILES = 5000


def _hash(data):
    return sha256(data).hexdigest()


def _relative(name):
    path = PurePosixPath(name)
    if path.is_absolute() or '..' in path.parts or '\\' in name or str(path) != name:
        raise ValueError('unsafe checkpoint path')
    return path


def create_checkpoint(roots, archive, *, now=None):
    if not isinstance(roots, dict) or not roots:
        raise ValueError('named artifact roots required')
    archive = Path(archive).resolve()
    if archive.exists():
        raise FileExistsError('checkpoint original already exists')
    entries, payloads, total = [], {}, 0
    for label, source in sorted(roots.items()):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', label):
            raise ValueError('invalid checkpoint root label')
        root = _feedback_path(source)
        if not root.is_dir() or archive.is_relative_to(root):
            raise ValueError('existing root required; archive must be outside its sources')
        paths = {}
        for path in sorted(root.rglob('*')):
            if path.is_symlink():
                raise ValueError('checkpoint source symlinks are unsupported')
            if not path.is_file():
                continue
            paths[path.relative_to(root).as_posix()] = path

        def read_record(name, max_bytes):
            with paths[name].open('rb') as stream:
                return stream.read(max_bytes + 1)

        dependencies = feedback_pool_dependencies(paths, read_record)
        for name, path in paths.items():
            if feedback_pool_file(name) and name not in dependencies:
                continue
            if path.name.endswith(('-wal', '-shm')) and path.with_name(path.name.rsplit('-', 1)[0]).suffix in {'.sqlite', '.db'}:
                continue
            kind = 'EXACT_SOURCE_BYTES'
            if path.suffix in {'.sqlite', '.db'}:
                with tempfile.TemporaryDirectory() as directory:
                    backup_path = Path(directory) / 'snapshot.sqlite'
                    source_db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
                    backup_db = sqlite3.connect(backup_path)
                    try:
                        source_db.backup(backup_db)
                        if backup_db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                            raise ValueError('SQLite backup integrity failure')
                    finally:
                        source_db.close(); backup_db.close()
                    data = backup_path.read_bytes()
                kind = 'DERIVED_CONSISTENT_SQLITE_BACKUP'
            else:
                data = path.read_bytes()
            total += len(data)
            if total > MAX_BYTES or len(entries) >= MAX_FILES:
                raise ValueError('checkpoint exceeds bounded archive limits')
            name = str(PurePosixPath('roots', label, path.relative_to(root).as_posix()))
            _relative(name)
            payloads[name] = data
            entries.append({'path': name, 'bytes': len(data), 'sha256': _hash(data), 'copy_kind': kind})
    if not entries:
        raise ValueError('no operational files to preserve')
    manifest = {'schema': 'prism.operational_checkpoint/v1',
                'created_at': now or datetime.now(timezone.utc).isoformat(),
                'roots': sorted(roots), 'files': entries, 'file_count': len(entries),
                'uncompressed_bytes': total,
                'forecast_saved_at_policy': 'Original payload timestamps retained; archive time is not a forecast timestamp'}
    encoded = json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2).encode()
    archive.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive, 'x', compression=ZIP_DEFLATED) as package:
        package.writestr('manifest.json', encoded)
        for name, data in payloads.items():
            package.writestr(name, data)
    return {'archive': str(archive), 'sha256': _hash(archive.read_bytes()),
            'bytes': archive.stat().st_size, 'manifest_sha256': _hash(encoded),
            'file_count': len(entries), 'roots': sorted(roots),
            'copied_forecasts_promoted': 0}


def restore_checkpoint(archive, destination, *, expected_sha256):
    archive, destination = Path(archive).resolve(), _feedback_path(destination)
    if not re.fullmatch('[a-f0-9]{64}', expected_sha256) or _hash(archive.read_bytes()) != expected_sha256:
        raise ValueError('checkpoint archive hash mismatch')
    with ZipFile(archive) as package:
        infos = package.infolist()
        names = [item.filename for item in infos]
        if (len(names) != len(set(names)) or len(names) > MAX_FILES + 1 or
                sum(item.file_size for item in infos) > MAX_BYTES + 2_000_000):
            raise ValueError('checkpoint archive entries or size rejected')
        for item in infos:
            _relative(item.filename)
            if item.is_dir() or stat.S_ISLNK(item.external_attr >> 16):
                raise ValueError('checkpoint must contain regular files')
        manifest = json.loads(package.read('manifest.json'))
        if manifest.get('schema') != 'prism.operational_checkpoint/v1':
            raise ValueError('checkpoint schema rejected')
        rows = manifest.get('files', [])
        expected = {row['path'] for row in rows}
        if (len(rows) != len(expected) or set(names) != expected | {'manifest.json'} or
                len(rows) != manifest.get('file_count')):
            raise ValueError('checkpoint manifest entry mismatch')
        verified, payloads = [], {}
        for row in rows:
            name = _relative(row['path'])
            if len(name.parts) < 3 or name.parts[0] != 'roots' or name.parts[1] not in manifest['roots']:
                raise ValueError('checkpoint root identity mismatch')
            data = package.read(str(name))
            if len(data) != row['bytes'] or _hash(data) != row['sha256']:
                raise ValueError('checkpoint content hash mismatch')
            target = _feedback_path(destination.joinpath(*name.parts[1:]))
            if destination not in target.resolve().parents:
                raise ValueError('checkpoint destination escapes restore root')
            if target.exists() and (not target.is_file() or target.read_bytes() != data):
                raise ValueError('restore conflicts with existing original')
            verified.append((target, data))
            payloads[str(name)] = data
        dependencies = feedback_pool_dependencies(payloads, lambda name, limit: payloads[name])
        if {name for name in payloads if feedback_pool_file(name)} != dependencies:
            raise ValueError('unreferenced shared feedback checkpoint blob')
    # Verify the entire package and all conflicts before creating any files.
    written = 0
    for target, data in verified:
        if target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as output:
            output.write(data)
        written += 1
    return {'schema': 'prism.operational_checkpoint_restore/v1',
            'verified_files': len(verified), 'new_files': written,
            'roots': {label: str(destination / label) for label in manifest['roots']},
            'original_forecast_timestamps_modified': False}
