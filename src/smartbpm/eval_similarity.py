"""Text similarity of proposals - for the evaluation report and review flags ONLY; it never changes validity.

Prose fields are normalised before comparison: activity names of the proposal are replaced by a placeholder, text is
lower-cased, punctuation and extra whitespace are removed. Two measures, both without new dependencies:
- `ratio`: difflib.SequenceMatcher ratio (character level, autojunk off), 0 = unrelated, 1 = identical;
- `jaccard`: token-set overlap (intersection / union of word sets).
"""
import difflib
from itertools import combinations
import json
from pathlib import Path
import re

PROSE = ('title', 'suggested_change', 'expected_mechanism', 'assumptions', 'risks', 'uncertainty')
NEAR_DUPLICATE_THRESHOLD = 0.90
PROMPTS = Path(__file__).parent / 'prompts'


def prose(rec):
    parts = []
    for field in PROSE:
        value = rec.get(field, '')
        parts.extend(value if isinstance(value, list) else [value])
    return ' '.join(str(p) for p in parts)


def normalise(text, activities=()):
    names = [re.escape(a) for a in sorted(set(activities), key=len, reverse=True) if a]
    if names:  # one pass, whole names only: a placeholder is never rewritten by a later (shorter) name
        text = re.sub(r'(?<!\w)(?:' + '|'.join(names) + r')(?!\w)', ' ACTIVITY ', text)
    text = re.sub(r'[^\w\s]', ' ', text.lower())
    return re.sub(r'\s+', ' ', text).strip()


def normalised(rec):
    return normalise(prose(rec), rec.get('affected_activities') or [])


def ratio(a, b):
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def jaccard(a, b):
    x, y = set(a.split()), set(b.split())
    return len(x & y) / len(x | y) if x | y else 1.0


def pair(a, b):
    return {'ratio': round(ratio(a, b), 4), 'jaccard': round(jaccard(a, b), 4)}


def similarity_report(proposals):
    """proposals: [{'selection_id', 'arm', 'rec'}] (valid proposals). Between arms per selection, and between
    selections within each arm."""
    texts = [{**p, 'text': normalised(p['rec'])} for p in proposals]
    by_selection = {}
    for p in texts:
        by_selection.setdefault(p['selection_id'], {})[p['arm']] = p['text']
    between_arms = [{'selection_id': s, **pair(v['groq_only'], v['groq_rag'])}
                    for s, v in sorted(by_selection.items()) if {'groq_only', 'groq_rag'} <= set(v)]
    between_selections = {}
    for arm in sorted({p['arm'] for p in texts}):
        rows = sorted((p for p in texts if p['arm'] == arm), key=lambda p: p['selection_id'])
        between_selections[arm] = [{'a': x['selection_id'], 'b': y['selection_id'], **pair(x['text'], y['text'])}
                                   for x, y in combinations(rows, 2)]
    def mean(values):
        values = list(values)
        return round(sum(values) / len(values), 4) if values else None
    return {'method': __doc__.split('\n\n')[1].strip(),
            'between_arms': between_arms,
            'between_selections': between_selections,
            'summary': {'between_arms_mean_ratio': mean(r['ratio'] for r in between_arms),
                        **{f'between_selections_mean_ratio_{arm}': mean(r['ratio'] for r in rows)
                           for arm, rows in between_selections.items()}}}


def previous_examples():
    """Example answers shown in earlier prompt versions (v2.2), normalised the same way as proposals."""
    lines = (PROMPTS / 'process_analyst_v2_2.txt').read_text(encoding='utf-8').splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith('EXAMPLE ONLY'))
    example = json.loads(lines[start + 2])['recommendations'][0]
    return {'prompt v2.2 example': normalised(example)}


def near_duplicate_flags(rec, examples=None, threshold=NEAR_DUPLICATE_THRESHOLD):
    """NON-BLOCKING warning when a proposal's prose nearly copies an earlier prompt example."""
    text = normalised(rec)
    flags = []
    for name, example in (examples or previous_examples()).items():
        score = ratio(text, example)
        if score >= threshold:
            flags.append(f'near-duplicate of a previous example ({name}; similarity {score:.2f}) - report only, '
                         'validity unchanged')
    return flags
