"""Small serialization/provenance utilities, with no ML/model dependencies."""
import json
from pathlib import Path

from smartbpm.io_utils import canonical, digest, file_hash  # noqa: F401  (re-exported for simulation modules)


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
