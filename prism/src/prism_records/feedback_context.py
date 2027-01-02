"""Lossless bounded feedback context storage shared by runners and archives."""
import gzip
import hashlib
import json
from pathlib import Path, PurePosixPath
import re

MAX_FEEDBACK_BYTES = 64 * 1024 * 1024
SHARED_FEEDBACK_SCHEMA = 'prism.feedback_context_reference/v1'
SHARED_PARTS_SCHEMA = 'prism.feedback_context_parts/v1'
FEEDBACK_BINDINGS = frozenset({'as_of', 'current_race_id', 'racecard_source_sha256', 'source_database_sha256'})
FEEDBACK_POOL_DIRECTORY = '.feedback-context-pool'


def feedback_context_file(name):
    name = PurePosixPath(name).name
    return name.startswith('feedback-context-') and name.endswith(('.json', '.json.gz'))


def feedback_pool_file(name):
    """Recognize only the pool's immutable hash-named direct children."""
    path = PurePosixPath(name)
    if FEEDBACK_POOL_DIRECTORY not in path.parts:
        return False
    if (path.is_absolute() or '..' in path.parts or '\\' in str(name)
            or path.parts.count(FEEDBACK_POOL_DIRECTORY) != 1 or len(path.parts) < 2
            or path.parts[-2] != FEEDBACK_POOL_DIRECTORY
            or not re.fullmatch(r'[a-f0-9]{64}\.json\.gz', path.name)):
        raise ValueError('invalid shared feedback pool namespace')
    return True


def feedback_pool_dependencies(names, read_bytes):
    """Validate retained contexts and return only their referenced pool members.

    The bounded reader can read a source tree or a ZIP without extracting it.
    Pool members are validated by the same decoder used by forecast runners.
    """
    names = set(map(str, names))
    for name in names:
        feedback_pool_file(name)
    used = set()

    def read_file(name, max_bytes):
        if name not in names:
            raise ValueError('shared feedback blob unavailable in archive sources')
        data = read_bytes(name, max_bytes)
        if len(data) > max_bytes:
            raise ValueError('feedback context exceeds byte limit')
        if feedback_pool_file(name):
            used.add(name)
        return data

    raw_names = sorted({name[:-3] if name.endswith('.gz') else name
                        for name in names if feedback_context_file(name)})
    for raw in raw_names:
        restored = []
        for name in (raw, raw + '.gz'):
            if name not in names:
                continue
            data = feedback_bytes(name, _read_file=read_file)
            value = json.loads(data.decode('utf-8'))
            # Retained contexts cannot silently move into another race folder.
            race = PurePosixPath(name).parent.name
            if (isinstance(value, dict) and value.get('schema') == 'prism.local_feedback_context/v1'
                    and re.fullmatch(r'\d{8}-(?:JRA|NAR)-[A-Z]+-\d{2}', race)
                    and value.get('current_race_id') != race):
                raise ValueError('feedback context archive race identity mismatch')
            restored.append(data)
        if len(restored) == 2 and restored[0] != restored[1]:
            raise ValueError('raw/gzip feedback context bytes disagree')
    return used


def _feedback_path(path):
    """Reject symlinks before reading or creating immutable storage."""
    path = Path(path).absolute()
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError('feedback context path symlink is forbidden')
    return path


def _feedback_bindings(value):
    return (isinstance(value, dict) and set(value) == FEEDBACK_BINDINGS
            and all(isinstance(item, str) for item in value.values())
            and 0 < len(value['as_of']) <= 64 and value['as_of'].isascii()
            and 0 < len(value['current_race_id']) <= 256 and value['current_race_id'].isascii()
            and all(re.fullmatch(r'[a-f0-9]{64}', value[key])
                    for key in ('racecard_source_sha256', 'source_database_sha256')))


def feedback_bytes(path, *, max_bytes=MAX_FEEDBACK_BYTES, _resolve_reference=True, _read_file=None):
    """Read a bounded, lossless context; suffix and gzip magic must agree."""
    if type(max_bytes) is not int or not 0 < max_bytes <= MAX_FEEDBACK_BYTES:
        raise ValueError('invalid feedback byte limit')
    path = _feedback_path(path) if _read_file is None else Path(path)
    compressed = path.name.endswith('.json.gz')
    if not compressed and path.suffix != '.json':
        raise ValueError('feedback context requires .json or .json.gz')
    if _read_file is None:
        with path.open('rb') as stream:
            encoded = stream.read(max_bytes + 1)
    else:
        encoded = _read_file(path.as_posix(), max_bytes)
    if len(encoded) > max_bytes:
        raise ValueError('feedback context exceeds byte limit')
    if encoded.startswith(b'\x1f\x8b') != compressed:
        raise ValueError('feedback context extension/magic mismatch')
    if compressed:
        import io
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(encoded)) as stream:
                data = stream.read(max_bytes + 1)
        except (OSError, EOFError) as error:
            raise ValueError('invalid gzip feedback context') from error
    else:
        data = encoded
    if len(data) > max_bytes:
        raise ValueError('expanded feedback context exceeds byte limit')
    # Validate strict UTF-8 now; parsing and hashing never use replacement text.
    value = json.loads(data.decode('utf-8'))
    if _resolve_reference and isinstance(value, dict) and value.get('schema') == SHARED_FEEDBACK_SCHEMA:
        return _shared_feedback_bytes(path, value, max_bytes=max_bytes, read_file=_read_file)
    return data


def _shared_feedback_bytes(path, reference, *, max_bytes, read_file=None):
    """Resolve one bounded content-addressed blob to the exact original bytes."""
    if set(reference) != {'schema', 'common', 'bindings', 'key_order', 'expanded_bytes', 'expanded_sha256'}:
        raise ValueError('invalid shared feedback reference fields')
    common, bindings, order = reference['common'], reference['bindings'], reference['key_order']
    if (not isinstance(common, dict) or set(common) != {'file', 'sha256', 'bytes'}
            or not isinstance(common.get('sha256'), str) or not re.fullmatch(r'[a-f0-9]{64}', common['sha256'])
            or common.get('file') != common['sha256'] + '.json.gz'
            or type(common.get('bytes')) is not int or not 0 < common['bytes'] <= max_bytes
            or not _feedback_bindings(bindings)
            or not isinstance(order, list) or any(not isinstance(key, str) for key in order)
            or len(set(order)) != len(order)
            or type(reference.get('expanded_bytes')) is not int or not 0 < reference['expanded_bytes'] <= max_bytes
            or not isinstance(reference.get('expanded_sha256'), str)
            or not re.fullmatch(r'[a-f0-9]{64}', reference['expanded_sha256'])):
        raise ValueError('invalid shared feedback reference identity or byte limit')
    pool = Path(path).parent.parent / '.feedback-context-pool'
    blob = _feedback_path(pool / common['file']) if read_file is None else pool / common['file']
    try:
        data = feedback_bytes(blob, max_bytes=max_bytes, _resolve_reference=False, _read_file=read_file)
    except OSError as error:
        raise ValueError('shared feedback blob unavailable') from error
    if len(data) != common['bytes'] or hashlib.sha256(data).hexdigest() != common['sha256']:
        raise ValueError('shared feedback blob hash or size mismatch')
    value = json.loads(data.decode('utf-8'))
    if (not isinstance(value, dict) or set(value) != {'schema', 'parts'}
            or value.get('schema') != SHARED_PARTS_SCHEMA or not isinstance(value.get('parts'), dict)):
        raise ValueError('invalid shared feedback blob schema')
    parts = value['parts']
    if (set(parts) & FEEDBACK_BINDINGS or set(order) != set(parts) | set(bindings)
            or any(not isinstance(part, str) for part in parts.values())):
        raise ValueError('invalid shared feedback parts or bindings')
    # Validate each fragment separately so it cannot inject another root field.
    for part in parts.values():
        json.loads(part)
    merged = {**parts, **{key: json.dumps(item, ensure_ascii=False) for key, item in bindings.items()}}
    fields = [json.dumps(key, ensure_ascii=False) + ': ' + merged[key] for key in order]
    size = 3 + max(0, len(fields) - 1) * 2 + sum(len(field.encode('utf-8')) for field in fields)
    if size != reference['expanded_bytes'] or size > max_bytes:
        raise ValueError('shared feedback expanded hash or byte limit mismatch')
    restored = ('{' + ', '.join(fields) + '}\n').encode('utf-8')
    if (len(restored) != reference['expanded_bytes'] or len(restored) > max_bytes
            or hashlib.sha256(restored).hexdigest() != reference['expanded_sha256']):
        raise ValueError('shared feedback expanded hash or byte limit mismatch')
    json.loads(restored.decode('utf-8'))
    return restored


def read_saved_feedback_context(path, *, max_bytes=MAX_FEEDBACK_BYTES):
    """Keep old raw originals authoritative; conflicting siblings fail closed."""
    path = _feedback_path(path)
    raw = Path(str(path)[:-3]) if path.name.endswith('.json.gz') else path
    zipped = Path(str(raw) + '.gz')
    raw_data = feedback_bytes(raw, max_bytes=max_bytes) if raw.exists() or raw.is_symlink() else None
    zipped_data = feedback_bytes(zipped, max_bytes=max_bytes) if zipped.exists() or zipped.is_symlink() else None
    if raw_data is not None and zipped_data is not None and raw_data != zipped_data:
        raise ValueError('raw/gzip feedback context bytes disagree')
    if raw_data is None and zipped_data is None:
        raise FileNotFoundError(path)
    return (raw if raw_data is not None else zipped,
            json.loads((raw_data if raw_data is not None else zipped_data).decode('utf-8')))
