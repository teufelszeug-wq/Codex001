"""Portable, hash-checked copies of private operational artifacts.

Forecast bytes are copied unchanged. Active SQLite databases use an explicitly
labelled consistent derived backup; the backup is not an original forecast.
"""
from datetime import datetime, timezone
import errno
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import stat
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile
from .feedback_context import (_feedback_path, feedback_pool_file,
                               feedback_pool_dependencies)

MAX_BYTES = 128 * 1024 * 1024
MAX_FILES = 5000
DEFAULT_RESTORE_RESERVE_BYTES = 20_000_000
RESTORE_BLOCK_BYTES = 4096
RESTORE_WORKING_ALLOWANCE_BYTES = 65_536


class RestoreStorageAdmissionError(ValueError):
    """Extraction was deferred; existing and completed partials stay intact."""

    def __init__(self, decision):
        self.decision = decision
        super().__init__('archive restore deferred: insufficient estimated storage')


def require_restore_storage(target_sizes, *, reserve_bytes=DEFAULT_RESTORE_RESERVE_BYTES,
                            stage='archive_restore'):
    """Admit only missing files on their actual destination filesystems.

    Round payloads to 4KiB and allow 4KiB per new file/directory plus 64KiB
    working metadata per filesystem. This estimate neither reserves space nor
    guarantees a later write. An identical retained restore has no probe/write.
    Callers must validate every archive byte and existing conflict first.
    """
    if type(reserve_bytes) is not int or reserve_bytes < 0:
        raise ValueError('restore reserve must be nonnegative integer decimal bytes')
    groups = {}
    for value, size in target_sizes:
        if type(size) is not int or size < 0:
            raise ValueError('invalid restore payload size')
        target = _feedback_path(value)
        parent, directories = target.parent, set()
        while not parent.is_dir():
            if parent.exists() or parent.parent == parent:
                raise ValueError('restore destination parent is not a directory')
            directories.add(str(parent))
            parent = parent.parent
        device = parent.stat().st_dev
        group = groups.setdefault(device, {'probe_directory': str(parent), 'new_files': 0,
            'payload_bytes': 0, 'rounded_payload_bytes': 0, 'directories': set()})
        group['new_files'] += 1
        group['payload_bytes'] += size
        group['rounded_payload_bytes'] += ((size + RESTORE_BLOCK_BYTES - 1)
                                           // RESTORE_BLOCK_BYTES) * RESTORE_BLOCK_BYTES
        group['directories'].update(directories)
    checks = []
    for group in groups.values():
        directories = len(group.pop('directories'))
        metadata = (group['new_files'] + directories) * RESTORE_BLOCK_BYTES
        estimated = group['rounded_payload_bytes'] + metadata + RESTORE_WORKING_ALLOWANCE_BYTES
        free = shutil.disk_usage(group['probe_directory']).free
        checks.append({**group, 'new_directories': directories, 'metadata_allowance_bytes': metadata,
            'working_allowance_bytes': RESTORE_WORKING_ALLOWANCE_BYTES,
            'estimated_write_bytes': estimated, 'reserve_bytes': reserve_bytes,
            'free_bytes': free, 'required_free_bytes': estimated + reserve_bytes,
            'admitted': free >= estimated + reserve_bytes})
    admitted = all(row['admitted'] for row in checks)
    decision = {'schema': 'prism.restore_storage_admission/v1',
        'status': 'ADMITTED' if admitted else 'DEFERRED_INSUFFICIENT_STORAGE',
        'admitted': admitted, 'stage': stage, 'observed_at': datetime.now(timezone.utc).isoformat(),
        'new_files': sum(row['new_files'] for row in checks),
        'additional_payload_bytes': sum(row['payload_bytes'] for row in checks),
        'reserve_bytes': reserve_bytes, 'filesystems': checks,
        'bytes_unit': 'decimal_bytes', 'estimate_only': True, 'space_reserved': False,
        'success_guaranteed': False, 'completed_new_files': 0}
    if not admitted:
        raise RestoreStorageAdmissionError(decision)
    return decision


def restore_enospc(error, decision, *, completed_new_files, target):
    """Retain actual ENOSPC evidence and every completed/incomplete target."""
    if error.errno != errno.ENOSPC:
        raise error
    incomplete = Path(target).exists()
    retained = {**decision, 'status': 'DEFERRED_INSUFFICIENT_STORAGE', 'admitted': False,
        'reason': 'ENOSPC_DURING_RESTORE', 'storage_exhausted': True,
        'error_type': type(error).__name__, 'error': str(error), 'errno': error.errno,
        'completed_new_files': completed_new_files, 'failed_target': str(target),
        'partial_files_retained': bool(completed_new_files or incomplete),
        'incomplete_target_retained': incomplete,
        'partial_status': 'UNVERIFIED_RESTORE_PARTIAL' if incomplete else None,
        'dependent_work_allowed': False}
    raise RestoreStorageAdmissionError(retained) from error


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


def restore_checkpoint(archive, destination, *, expected_sha256,
                       reserve_bytes=DEFAULT_RESTORE_RESERVE_BYTES):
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
    # Verify the entire package and all conflicts before capacity admission.
    admission = require_restore_storage([(target, len(data)) for target, data in verified
                                         if not target.exists()],
                                        reserve_bytes=reserve_bytes, stage='checkpoint_extract')
    written = 0
    for target, data in verified:
        target = _feedback_path(target)
        if target.exists():
            if not target.is_file() or target.read_bytes() != data:
                raise ValueError('restore conflicts with existing original')
            continue
        try:
            # A concurrent writer can consume space after the whole-plan check.
            require_restore_storage([(target, len(data))], reserve_bytes=reserve_bytes,
                                    stage='checkpoint_extract')
            target = _feedback_path(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('xb') as output:
                output.write(data)
        except RestoreStorageAdmissionError as error:
            error.decision['completed_new_files'] = written
            error.decision['partial_files_retained'] = bool(written)
            raise
        except OSError as error:
            restore_enospc(error, admission, completed_new_files=written, target=target)
        written += 1
    return {'schema': 'prism.operational_checkpoint_restore/v1',
            'verified_files': len(verified), 'new_files': written,
            'roots': {label: str(destination / label) for label in manifest['roots']},
            'original_forecast_timestamps_modified': False, 'storage_admission': admission}
