"""Admission for new publication work; existing papers and QA remain readable."""
from datetime import datetime, timezone
import errno
from pathlib import Path
import shutil
from uuid import uuid4

DEFAULT_RESERVE_BYTES = 20_000_000
STARTUP_WORKING_BYTES = 2_000_000
RECEIPT_ALLOWANCE_BYTES = 500_000
ESTIMATED_BLOCK_BYTES = 4096
JSON_METADATA_ALLOWANCE_BYTES = 8192


class PaperStorageAdmissionError(ValueError):
    def __init__(self, decision):
        self.decision = decision
        if decision.get('storage_exhausted'):
            message = 'paper write deferred after ENOSPC; incomplete output may exist'
        else:
            message = (f"paper write deferred: {decision['free_bytes']} free bytes < "
                       f"{decision['required_free_bytes']} estimated required bytes")
        super().__init__(message)


def _integer(value, name):
    if type(value) is not int or value < 0:
        raise ValueError(name + ' must be nonnegative integer decimal bytes')
    return value


def _probe_directory(path):
    # Probe the actual destination volume without creating a missing output.
    probe = Path(path).expanduser().resolve(strict=False)
    while not probe.is_dir():
        if probe.exists() or probe.is_symlink():
            raise ValueError('paper output or ancestor is not a directory')
        if probe.parent == probe:
            raise ValueError('no existing directory for paper storage probe')
        probe = probe.parent
    return probe


def validate_paper_output(path):
    """Cheap directory validation, without a free-space probe or any write."""
    _probe_directory(path)


def _decision(path, *, stage, reserve_bytes, payload_bytes, additional_bytes, **fields):
    reserve_bytes = _integer(reserve_bytes, 'reserve_bytes')
    probe = _probe_directory(path)
    free = shutil.disk_usage(probe).free
    required = reserve_bytes + additional_bytes
    return {'schema': 'prism.paper_storage_admission/v1', 'stage': stage,
            'status': 'ADMITTED' if free >= required else 'DEFERRED_INSUFFICIENT_STORAGE',
            'admitted': free >= required, 'observed_at': datetime.now(timezone.utc).isoformat(),
            'probe_directory': str(probe), 'free_bytes': free,
            'required_free_bytes': required, 'reserve_bytes': reserve_bytes,
            'payload_bytes': payload_bytes, 'bytes_unit': 'decimal_bytes',
            'estimate_only': True, 'space_reserved': False, 'success_guaranteed': False,
            **fields}


def require_publication_storage(path, *, reserve_bytes=DEFAULT_RESERVE_BYTES):
    """Allow a fixed 2M startup estimate before any publication directories.

    This is the edition volume's working allowance. It is not a bound on raw,
    model, restore, fallback-history or upstream input-export writes.
    """
    decision = _decision(path, stage='publication_startup', reserve_bytes=reserve_bytes,
                         payload_bytes=0, additional_bytes=STARTUP_WORKING_BYTES,
                         working_allowance_bytes=STARTUP_WORKING_BYTES)
    if not decision['admitted']:
        raise PaperStorageAdmissionError(decision)
    return decision


def require_render_storage(path, file_sizes, *, reserve_bytes=DEFAULT_RESERVE_BYTES):
    """Budget actual RAM-serialized artifacts, rounded separately per file."""
    sizes = [_integer(value, 'artifact size') for value in file_sizes]
    rounded = sum(((value + ESTIMATED_BLOCK_BYTES - 1) // ESTIMATED_BLOCK_BYTES)
                  * ESTIMATED_BLOCK_BYTES for value in sizes)
    decision = _decision(path, stage='paper_artifact_write', reserve_bytes=reserve_bytes,
                         payload_bytes=sum(sizes),
                         additional_bytes=rounded + RECEIPT_ALLOWANCE_BYTES,
                         artifact_files=len(sizes), block_rounded_estimate_bytes=rounded,
                         estimated_block_bytes=ESTIMATED_BLOCK_BYTES,
                         receipt_allowance_bytes=RECEIPT_ALLOWANCE_BYTES,
                         payload_basis='actual RAM-serialized new PDF/PNG/layout bytes')
    if not decision['admitted']:
        raise PaperStorageAdmissionError(decision)
    return decision


def require_research_storage(path, file_sizes, *, reserve_bytes=DEFAULT_RESERVE_BYTES):
    """Budget the complete new research JSON/HTML pair before its directory.

    This is an estimate, not reserved space. Each full temporary is rounded
    separately; metadata includes each artifact and every missing directory.
    """
    sizes = [_integer(value, 'research artifact size') for value in file_sizes]
    if len(sizes) != 2:
        raise ValueError('research paper requires exactly two artifacts')
    rounded = sum(((value + ESTIMATED_BLOCK_BYTES - 1) // ESTIMATED_BLOCK_BYTES)
                  * ESTIMATED_BLOCK_BYTES for value in sizes)
    metadata = JSON_METADATA_ALLOWANCE_BYTES * len(sizes)
    ancestor = Path(path).expanduser().absolute()
    missing_directories = 0
    while not ancestor.is_dir():
        if ancestor.exists() or ancestor.is_symlink():
            raise ValueError('research output or ancestor is not a directory')
        missing_directories += 1
        if ancestor.parent == ancestor:
            raise ValueError('no existing directory for research storage probe')
        ancestor = ancestor.parent
    directory_allowance = JSON_METADATA_ALLOWANCE_BYTES * missing_directories
    decision = _decision(path, stage='research_paper_artifact_write', reserve_bytes=reserve_bytes,
                         payload_bytes=sum(sizes),
                         additional_bytes=rounded + metadata + directory_allowance,
                         artifact_files=len(sizes), block_rounded_estimate_bytes=rounded,
                         estimated_block_bytes=ESTIMATED_BLOCK_BYTES,
                         metadata_allowance_bytes=metadata,
                         directory_allowance_bytes=directory_allowance,
                         missing_directory_count=missing_directories,
                         payload_basis='actual once-serialized UTF-8 research JSON/HTML temporary bytes; no old-target space credit')
    if not decision['admitted']:
        raise PaperStorageAdmissionError(decision)
    return decision


def _require_serialized_storage(path, payload_bytes, *, reserve_bytes, stage, label, basis):
    payload_bytes = _integer(payload_bytes, label + ' payload bytes')
    rounded = ((payload_bytes + ESTIMATED_BLOCK_BYTES - 1) // ESTIMATED_BLOCK_BYTES) * ESTIMATED_BLOCK_BYTES
    decision = _decision(Path(path).parent, stage=stage, reserve_bytes=reserve_bytes,
                         payload_bytes=payload_bytes,
                         additional_bytes=rounded + JSON_METADATA_ALLOWANCE_BYTES,
                         output_path=str(path), block_rounded_estimate_bytes=rounded,
                         estimated_block_bytes=ESTIMATED_BLOCK_BYTES,
                         metadata_allowance_bytes=JSON_METADATA_ALLOWANCE_BYTES,
                         payload_basis=basis)
    if not decision['admitted']:
        raise PaperStorageAdmissionError(decision)
    return decision


def require_json_storage(path, payload_bytes, *, reserve_bytes=DEFAULT_RESERVE_BYTES):
    """Budget the full new temporary JSON beside any retained mutable target."""
    return _require_serialized_storage(path, payload_bytes, reserve_bytes=reserve_bytes,
        stage='publication_json_write', label='JSON',
        basis='actual once-serialized UTF-8 JSON temporary bytes; no old-target space credit')


def require_text_storage(path, payload_bytes, *, reserve_bytes=DEFAULT_RESERVE_BYTES):
    """Budget exact new UTF-8 article bytes with the same allocation overhead."""
    return _require_serialized_storage(path, payload_bytes, reserve_bytes=reserve_bytes,
        stage='roundtable_markdown_write', label='text',
        basis='actual once-serialized UTF-8 text temporary bytes; no old-target space credit')


def _write_paper_bytes(path, data, *, reserve_bytes, replace, admit, stage, label, saved_field):
    """Persist already serialized bytes through a unique, exclusive temporary.

    New originals use an exclusive hard link; only an explicitly mutable state
    may atomically replace an existing regular file. Failed temporaries remain
    available for inspection. No output directory is created here.
    """
    import os
    path = Path(path)
    if not isinstance(data, bytes) or type(replace) is not bool:
        raise TypeError('serialized ' + label + ' bytes and a boolean replacement policy required')
    if not path.parent.is_dir():
        raise ValueError(label + ' output parent must already be a directory')
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(label + ' target must be an absent path or regular file')
    if path.exists() and not replace:
        raise FileExistsError('immutable ' + label + ' output already exists: ' + str(path))
    decision = admit(path, len(data), reserve_bytes=reserve_bytes)
    temporary = path.with_name(path.name + '.' + uuid4().hex + '.tmp')
    committed = False
    try:
        with temporary.open('xb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if replace:
            os.replace(temporary, path)
        else:
            os.link(temporary, path)
            committed = True
            temporary.unlink()
        committed = True
    except OSError as error:
        deferred = paper_write_full(temporary, error, stage=stage, decision=decision,
                                    completed_files=[path] if committed else [])
        deferred.decision.update(temporary_path=str(temporary), target_committed=committed,
                                 mutable_target_replace=replace)
        raise deferred from error
    return {**decision, saved_field: True, 'mutable_target_replace': replace}


def write_paper_json_bytes(path, data, *, reserve_bytes=DEFAULT_RESERVE_BYTES, replace=False):
    """Keep the existing JSON API, labels and explicitly mutable state policy."""
    return _write_paper_bytes(path, data, reserve_bytes=reserve_bytes, replace=replace,
        admit=require_json_storage, stage='publication_json_write', label='JSON', saved_field='json_saved')


def write_paper_text_bytes(path, data, *, reserve_bytes=DEFAULT_RESERVE_BYTES):
    """Persist a new immutable article, never replace a retained edition."""
    return _write_paper_bytes(path, data, reserve_bytes=reserve_bytes, replace=False,
        admit=require_text_storage, stage='roundtable_markdown_write', label='text', saved_field='text_saved')


def paper_write_full(path, error, *, stage, decision=None, completed_files=()):
    """Preserve a real ENOSPC as a typed deferral without claiming free<budget."""
    if not isinstance(error, OSError) or error.errno != errno.ENOSPC:
        raise error
    return PaperStorageAdmissionError({**(decision or {}),
        'schema': 'prism.paper_storage_admission/v1', 'stage': stage,
        'status': 'DEFERRED_INSUFFICIENT_STORAGE', 'admitted': False,
        'observed_at': datetime.now(timezone.utc).isoformat(),
        'failure_basis': 'ENOSPC_DURING_PAPER_WRITE', 'errno': errno.ENOSPC,
        'storage_exhausted': True, 'partial_work_may_exist': True,
        'partial_files_retained': True, 'incomplete_output': str(path),
        'completed_new_files': [str(value) for value in completed_files],
        'dependent_work_allowed': False, 'space_reserved': False,
        'success_guaranteed': False})
