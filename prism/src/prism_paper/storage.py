"""Admission for new publication work; existing papers and QA remain readable."""
from datetime import datetime, timezone
import errno
from pathlib import Path
import shutil

DEFAULT_RESERVE_BYTES = 20_000_000
STARTUP_WORKING_BYTES = 2_000_000
RECEIPT_ALLOWANCE_BYTES = 500_000
ESTIMATED_BLOCK_BYTES = 4096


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
