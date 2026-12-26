"""Read unchanged source references from an explicitly pinned restored bundle.

This is a reader for an already restored forward-evidence directory, not an
extractor, an authenticity service, or a complete database restore. Original
absolute paths are opaque manifest keys. They are never opened or rewritten.
"""
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re


MAX_MANIFEST_BYTES = 4_000_000
MAX_MANIFEST_ENTRIES = 5000
MAX_METADATA_BYTES = 1_000_000


def _regular_path(path):
    path = Path(path).absolute()
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError('restored source symlinks are forbidden')
    if not path.is_file():
        raise ValueError('restored source file is missing or not regular')
    return path


def _bounded_read(path, limit):
    path = _regular_path(path)
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError('restored source exceeds byte limit')
    return data


def _path_string(value, *, absolute):
    if not isinstance(value, str) or not value or '\\' in value or '\x00' in value:
        raise ValueError('invalid restored source manifest path')
    path = PurePosixPath(value)
    if (path.is_absolute() is not absolute or '..' in path.parts
            or str(path) != value or value == '.'):
        raise ValueError('invalid restored source manifest path')
    return value


def _digest(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{64}', value):
        raise ValueError('restored source requires an exact SHA256')
    return value


class RestoredSourceResolver:
    """Resolve retained path strings only through a caller-pinned manifest.

    ``expected_manifest_sha256`` must come from the retained checkpoint/index,
    rather than a digest newly inferred from an untrusted restoration. The
    manifest's SHA/size and the caller's source metadata checks both apply.
    No lookup falls back to the original path, a basename or a matching SHA.
    """

    def __init__(self, manifest_path, restored_root, *, expected_manifest_sha256):
        expected = _digest(expected_manifest_sha256)
        root = Path(restored_root).absolute()
        if any(part.is_symlink() for part in (root, *root.parents)) or not root.is_dir():
            raise ValueError('restored source root must be a non-symlink directory')
        data = _bounded_read(manifest_path, MAX_MANIFEST_BYTES)
        if sha256(data).hexdigest() != expected:
            raise ValueError('restored source manifest SHA mismatch')
        manifest = json.loads(data)
        if not isinstance(manifest, dict):
            raise ValueError('invalid restored source manifest schema or entries')
        entries = manifest.get('entries')
        if (manifest.get('schema') != 'prism.forward_evidence_bundle/v2'
                or not isinstance(entries, list) or not 0 < len(entries) <= MAX_MANIFEST_ENTRIES):
            raise ValueError('invalid restored source manifest schema or entries')
        mapping, archive_paths = {}, set()
        for row in entries:
            if not isinstance(row, dict):
                raise ValueError('invalid restored source manifest entry')
            original = _path_string(row.get('original_path'), absolute=True)
            relative = _path_string(row.get('archive_path'), absolute=False)
            size, digest = row.get('bytes'), _digest(row.get('sha256'))
            if type(size) is not int or size < 0:
                raise ValueError('invalid restored source manifest byte count')
            if original in mapping or relative in archive_paths:
                raise ValueError('duplicate restored source manifest mapping')
            mapping[original] = (relative, size, digest)
            archive_paths.add(relative)
        self.restored_root = root
        self.manifest_sha256 = expected
        self._mapping = mapping

    def read(self, original_path, *, max_bytes):
        """Read one explicitly mapped file and verify its pinned bytes."""
        if type(max_bytes) is not int or max_bytes < 0:
            raise ValueError('invalid restored source read limit')
        original = _path_string(original_path, absolute=True)
        if original not in self._mapping:
            raise ValueError('original source path absent from pinned restore manifest')
        relative, size, digest = self._mapping[original]
        if size > max_bytes:
            raise ValueError('restored source exceeds byte limit')
        path = self.restored_root / relative
        data = _bounded_read(path, max_bytes)
        if len(data) != size or sha256(data).hexdigest() != digest:
            raise ValueError('restored source bytes do not match manifest SHA or size')
        return data
