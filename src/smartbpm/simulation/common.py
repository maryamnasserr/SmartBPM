"""Small serialization/provenance utilities, with no ML/model dependencies."""
import hashlib
import json
from pathlib import Path


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def file_hash(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + '\n'
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(content, encoding='utf-8')
    temporary.replace(path)


def protected_hashes(root):
    root = Path(root)
    paths = [*sorted((root/'data/raw').glob('*')), *sorted((root/'data/processed').glob('*.parquet')),
             *sorted((root/'outputs/models').rglob('*'))]
    return {p.relative_to(root).as_posix(): file_hash(p) for p in paths if p.is_file()}
