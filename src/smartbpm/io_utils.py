"""Single source of the project's serialization and hashing helpers.

Every provenance hash, evidence ID and model/simulation ID in SmartBPM is derived from
these functions, so their output bytes must never change. tests/test_io_utils.py pins
them to reference hashes recorded before the helpers were consolidated.
"""
import hashlib
import json
from pathlib import Path


def canonical(value):
    """Deterministic compact JSON: sorted keys, no whitespace, UTF-8 text, finite numbers only."""
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def digest(value):
    """SHA-256 hex digest of canonical(value) encoded as UTF-8."""
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


def file_hash(path):
    """SHA-256 hex digest of a file's bytes."""
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def portable_path(path, root=None):
    """Repo-relative POSIX path for provenance records, so reports carry no machine-specific prefix.

    Without `root`, or for a path outside `root`, the resolved absolute path is returned unchanged.
    """
    path = Path(path).resolve()
    if root is not None:
        try:
            return path.relative_to(Path(root).resolve()).as_posix()
        except ValueError:
            pass
    return str(path)


def reject_duplicate_keys(error):
    """json.loads object_pairs_hook that raises `error` (an exception instance) on a repeated key."""
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise error
            result[key] = value
        return result
    return pairs
