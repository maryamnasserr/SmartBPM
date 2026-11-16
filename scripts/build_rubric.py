"""Build the BLIND rubric sheet for Block 6 from the valid PRIMARY attempts of one prompt version. Nothing is sent.

    .\\.venv\\Scripts\\python.exe scripts/build_rubric.py            # writes outputs/eval/rubric/rubric_blind.csv + rubric_key.csv

- Prompt version: the current PROMPT_VERSION by default (v2.3 = final run); --prompt-version for archived runs.
- One row per valid primary proposal, shuffled, with random anonymous IDs (seed recorded in the key file).
- Only proposal content is shown. Anything that could reveal the arm is removed or normalised: source citations,
  passage and source IDs ("[source]"), RAG wording, and trailing full stops (which differed between the arms).
- The unblinding key starts with the line "DO NOT OPEN UNTIL SCORING IS DONE" and records a content hash per row,
  so `score_rubric.py --check` can confirm the sheet was not altered except for the score columns.
- Refuses to overwrite a sheet that already holds any score.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import random
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

RUBRIC = ['factual_correctness', 'process_rule_awareness', 'citation_validity', 'domestic_scope_relevance',
          'unsupported_claims', 'actionability', 'simulation_compatibility', 'explanation_quality']
CONTENT = ['title', 'intervention', 'transition_or_activity', 'relative_change', 'suggested_change',
           'expected_mechanism', 'assumptions', 'risks', 'uncertainty', 'cited_evidence']
BLIND_COLUMNS = ['anon_id'] + CONTENT + RUBRIC + ['comment']
KEY_COLUMNS = ['anon_id', 'selection_id', 'arm', 'request_key', 'generation_id', 'raw_response_path', 'content_sha256']
KEY_WARNING = 'DO NOT OPEN UNTIL SCORING IS DONE'
DEFAULT_SEED = 20261113
OUT_DIR = ROOT / 'outputs/eval/rubric'


def current_version():
    from smartbpm.recommendation_llm import PROMPT_VERSION
    return PROMPT_VERSION


def manifest_for(version):
    return ROOT / f'outputs/eval/attempts_manifest_v{version}.json'


MANIFEST = manifest_for(current_version())
EVAL_DB = ROOT / 'outputs/eval/eval_recommendations.sqlite3'
# Arm-revealing tokens: passage IDs (OFF-002), source IDs (S1), and RAG vocabulary.
PASSAGE_ID = re.compile(r'\b[A-Z]{2,}-\d{3}\b')
SOURCE_ID = re.compile(r'\bS[1-9]\d*\b')
RAG_WORDS = re.compile(r'\b(?:RAG|retriev\w*|documented (?:process )?knowledge|passages?|groq_rag|groq_only)\b', re.I)
INTERVENTION_NAMES = {'observed_gap_scale_adjustment': 'Shorten the recorded gap on one transition',
                      'repeat_probability_adjustment': 'Reduce how often one activity is repeated'}


def neutral(text):
    """Remove arm-revealing tokens and normalise punctuation/whitespace (identical treatment for every row)."""
    text = PASSAGE_ID.sub('[source]', str(text))
    text = SOURCE_ID.sub('[source]', text)
    text = RAG_WORDS.sub('[source]', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return re.sub(r'[.;\s]+$', '', text)


def evidence_text(item):
    facts = item['facts']
    if item['kind'] == 'observed_gap':
        return (f"{item['evidence_id']} observed gap {facts['source']} -> {facts['target']}: "
                f"{facts['case_count']} cases, median {facts['median_hours']:.1f} h, p90 {facts['p90_hours']:.1f} h, "
                f"mean {facts['mean_hours']:.1f} h")
    if item['kind'] == 'repetition':
        return (f"{item['evidence_id']} repetition of {facts['activity']}: {facts['cases']} of {facts['cohort_cases']} "
                f"cases, {facts['excess_occurrences']} extra occurrences")
    return f"{item['evidence_id']} {item['kind']}"


def blind_row(rec, evidence):
    gap = rec['intervention_type'] == 'observed_gap_scale_adjustment'
    row = {'title': neutral(rec['title']),
           'intervention': INTERVENTION_NAMES[rec['intervention_type']],
           'transition_or_activity': ' -> '.join(rec['affected_activities']) if gap else rec['target_activity'],
           'relative_change': ' / '.join(f"{s['name']} {s['relative_change']:+.2f}" for s in rec['proposed_scenarios']),
           'suggested_change': neutral(rec['suggested_change']),
           'expected_mechanism': neutral(rec['expected_mechanism']),
           'assumptions': ' | '.join(neutral(a) for a in rec['assumptions']),
           'risks': ' | '.join(neutral(a) for a in rec['risks']),
           'uncertainty': ' | '.join(neutral(a) for a in rec['uncertainty']),
           'cited_evidence': ' | '.join(evidence_text(e) for e in evidence)}
    return row


def content_hash(row):
    return hashlib.sha256(json.dumps({k: row[k] for k in CONTENT}, sort_keys=True, ensure_ascii=False)
                          .encode('utf-8')).hexdigest()


def proposals(manifest_path=MANIFEST, db_path=EVAL_DB, prompt_version=None):
    """Valid PRIMARY attempts of one prompt version (manifest primary_comparison) joined with their generation."""
    from smartbpm.recommendation_repository import RecommendationRepository
    manifest = json.loads(Path(manifest_path).read_text(encoding='utf-8'))
    version = prompt_version or current_version()
    if manifest.get('prompt_version') != version:
        raise ValueError(f'The manifest is not for prompt v{version}')
    records = {r['generation']['generation_id']: r for r in RecommendationRepository(db_path).recommendations()}
    found = []
    for attempt in manifest['primary_comparison']:
        if attempt['role'] != 'primary' or attempt['prompt_version'] != version or attempt['status'] != 'valid_stored':
            continue
        record = records.get(attempt['generation_id'])
        if record is None:
            raise ValueError(f"Generation {attempt['generation_id']} missing from {db_path}")
        found.append((attempt, record))
    return found


def has_scores(path):
    if not Path(path).exists():
        return False
    with open(path, encoding='utf-8', newline='') as handle:
        return any(any((row.get(item) or '').strip() for item in RUBRIC) or (row.get('comment') or '').strip()
                   for row in csv.DictReader(handle))


def build(out_dir=OUT_DIR, seed=DEFAULT_SEED, manifest_path=MANIFEST, db_path=EVAL_DB, prompt_version=None):
    out_dir = Path(out_dir)
    blind_path, key_path = out_dir / 'rubric_blind.csv', out_dir / 'rubric_key.csv'
    if has_scores(blind_path):
        raise FileExistsError(f'{blind_path} already contains scores; it is never overwritten')
    rng = random.Random(seed)
    version = prompt_version or current_version()
    items = proposals(manifest_path, db_path, version)
    rng.shuffle(items)
    ids = set()
    blind, key = [], []
    for attempt, record in items:
        anon = f'P{rng.randrange(1000, 10000)}'
        while anon in ids:
            anon = f'P{rng.randrange(1000, 10000)}'
        ids.add(anon)
        row = blind_row(record['content'], record['evidence_provenance'])
        blind.append({'anon_id': anon, **row, **{item: '' for item in RUBRIC}, 'comment': ''})
        key.append({'anon_id': anon, 'selection_id': attempt['selection_id'], 'arm': attempt['arm'],
                    'request_key': attempt['request_key'], 'generation_id': attempt['generation_id'],
                    'raw_response_path': attempt['raw_response_path'], 'content_sha256': content_hash(row)})
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(blind_path, 'w', encoding='utf-8-sig', newline='') as handle:  # BOM so Excel opens UTF-8 correctly
        writer = csv.DictWriter(handle, fieldnames=BLIND_COLUMNS)
        writer.writeheader()
        writer.writerows(blind)
    with open(key_path, 'w', encoding='utf-8', newline='') as handle:
        handle.write(KEY_WARNING + '\n')
        handle.write(f'# seed={seed}; rows={len(key)}; prompt_version={version}; '
                     f'source={Path(manifest_path).name} primary_comparison (valid only)\n')
        writer = csv.DictWriter(handle, fieldnames=KEY_COLUMNS)
        writer.writeheader()
        writer.writerows(key)
    return blind_path, key_path, len(blind)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--out-dir', type=Path, default=OUT_DIR)
    parser.add_argument('--seed', type=int, default=DEFAULT_SEED)
    parser.add_argument('--prompt-version', default=None, help='default: the current prompt version')
    args = parser.parse_args(argv)
    version = args.prompt_version or current_version()
    blind, key, n = build(args.out_dir, args.seed, manifest_for(version), EVAL_DB, version)
    print(f'{n} blind rows written to {blind}; unblinding key in {key} (do not open until scoring is done).')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
