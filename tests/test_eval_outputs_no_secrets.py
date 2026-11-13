"""No credential may ever be stored in evaluation outputs (raw responses, summaries, manifests, ledger databases)."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / 'outputs/eval'
PATTERNS = [
    re.compile(rb'gsk_[A-Za-z0-9]{10,}'),                                   # Groq keys
    re.compile(rb'(?i)authorization["\']?\s*[:=]'),                         # Authorization headers
    re.compile(rb'(?i)bearer\s+[A-Za-z0-9_\-\.]{12,}'),                     # Bearer tokens
    re.compile(rb'GROQ_API_KEY\s*[=:]\s*["\']?[A-Za-z0-9_\-]{8,}'),         # key assignments
    re.compile(b'g\x00s\x00k\x00_\x00(?:[A-Za-z0-9]\x00){10,}'),            # UTF-16 keys (e.g. inside SQLite text)
]


def scan(folder):
    hits = []
    for path in sorted(p for p in folder.rglob('*') if p.is_file()):
        data = path.read_bytes()
        hits += [f'{path.relative_to(folder)}: pattern {i}' for i, pattern in enumerate(PATTERNS) if pattern.search(data)]
    return hits  # paths and pattern numbers only, never the matched text


def test_eval_outputs_contain_no_keys_or_authorization_headers():
    assert EVAL.exists()
    assert scan(EVAL) == []


def test_scanner_detects_planted_secrets(tmp_path):
    fake = 'gsk_' + 'X' * 30
    (tmp_path / 'a.json').write_text(f'{{"api": "{fake}"}}', encoding='utf-8')
    (tmp_path / 'b.json').write_text('{"headers": {"Authorization": "Bearer abcdefghijklmnop"}}', encoding='utf-8')
    (tmp_path / 'c.bin').write_bytes(fake.encode('utf-16-le'))
    (tmp_path / 'clean.json').write_text('{"note": "GROQ_API_KEY is read from the environment"}', encoding='utf-8')
    hits = scan(tmp_path)
    assert {h.split(':')[0] for h in hits} == {'a.json', 'b.json', 'c.bin'}
    assert all(fake not in h for h in hits)
