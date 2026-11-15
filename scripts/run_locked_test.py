"""Locked final ML test, exactly as pre-registered in docs/LOCKED_TEST_PROTOCOL.md. Runs ONCE, only when authorised.

    # Rehearsal on VALIDATION (allowed any time; must reproduce the stored validation metrics):
    .\\.venv\\Scripts\\python.exe scripts/run_locked_test.py --partition validation
    # The single test run (Block 9, after the owner fills the protocol's "Authorised by / Date" line):
    .\\.venv\\Scripts\\python.exe scripts/run_locked_test.py --confirm-protocol docs/LOCKED_TEST_PROTOCOL.md --i-am-authorised

The test partition is refused unless (1) the protocol has a filled "Authorised by: <name>  Date: YYYY-MM-DD" line,
(2) --i-am-authorised is given, and (3) no result exists yet (run once). Refusals happen before any data is read.
Every frozen hash in protocol §1 must match. Only aggregate metrics are printed or written - never a case or row.
"""
import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

PROTOCOL = ROOT / 'docs/LOCKED_TEST_PROTOCOL.md'
OUTPUT = ROOT / 'outputs/reports/final/locked_test_result.json'
MODELS = 'outputs/models/day11_12'
DATASET = 'data/processed/domestic_declarations_ml_ready.parquet'
FROZEN_SHA256 = {  # protocol §1
    f'{MODELS}/selected_model.joblib': '0b81d32320be97af85525352f10ced549d970508cdb605954701e3f0b4ba1ba1',
    f'{MODELS}/models.joblib': 'b36200a6dc3862651ffdf65a54de3b6cb0b4f9f635581180ca6a598de7abfd11',
    f'{MODELS}/manifest.json': 'bba4a07e203856962a73cc8838281e716138f9a09d819f3d74dcdd0c2862fb4c',
    f'{MODELS}/validation_report.json': 'bf624daae7048b5e806fd55fcebe46bdbb32d5672356a31d67d5112804a6bf22',
    DATASET: '7d6839bacf3376569eb3e94ffc5979d33d4c350875f80887dd76f0fd3437e716',
}
DECISION_THRESHOLD = 0.22
OUTCOME_THRESHOLD_DAYS = 11.105428240740741
TEST_CASES = 2001
TEST_IDS_SHA256 = '9802ac0e920b3efe5b7c77c6305b974f38335afd760caa9079690a5b255539ef'
BOOTSTRAP = {'n_resamples': 2000, 'seed': 42, 'level': 0.95}
AUTH_LINE = re.compile(r'^Authorised by:\s*(?P<who>.*?)\s+Date:\s*(?P<date>\S*)\s*$', re.M)


class Refused(Exception):
    pass


def authorisation(protocol_path):
    """(name, date) from a FILLED 'Authorised by / Date' line, else Refused. Reads only the protocol text."""
    text = Path(protocol_path).read_text(encoding='utf-8')
    match = AUTH_LINE.search(text)
    if not match:
        raise Refused('The protocol has no "Authorised by: ... Date: ..." line')
    who, when = match.group('who').strip(), match.group('date').strip()
    if not who or '___' in who or not re.search(r'[A-Za-z]', who):
        raise Refused('The protocol "Authorised by" field is not filled in')
    try:
        date.fromisoformat(when)
    except ValueError:
        raise Refused('The protocol "Date" field must be a date such as 2026-11-14') from None
    return who, when


def check_frozen(root):
    from smartbpm.io_utils import file_hash
    actual = {name: file_hash(Path(root) / name) for name in FROZEN_SHA256}
    wrong = [name for name, digest in FROZEN_SHA256.items() if actual[name] != digest]
    if wrong:
        raise Refused(f'Frozen artifact hash mismatch (do not run): {wrong}')
    manifest = json.loads((Path(root) / MODELS / 'manifest.json').read_text(encoding='utf-8'))
    report = json.loads((Path(root) / MODELS / 'validation_report.json').read_text(encoding='utf-8'))
    forest = next(r for r in report['comparison'] if r['family'] == 'forest')
    if manifest['selected_model'] != 'forest' or forest['recommended_threshold'] != DECISION_THRESHOLD \
            or manifest['outcome_threshold_days'] != OUTCOME_THRESHOLD_DAYS:
        raise Refused('Frozen model, decision threshold or outcome threshold differs from the protocol')
    return actual, manifest, report


def partition_rows(root, partition, manifest):
    """Rows of ONE partition. Validation is read under the locked-test guard; test only on the authorised path."""
    import hashlib
    import pandas as pd
    from smartbpm.ml_training import C
    from smartbpm.ml_training import forbid_test_reads
    source = Path(root) / DATASET
    if partition == 'validation':
        with forbid_test_reads():
            rows = pd.read_parquet(source, filters=[('split', '==', 'validation')])
        if rows[C.case].tolist() != manifest['validation_case_ids']:
            raise Refused('Validation case IDs differ from the manifest')
        return rows
    rows = pd.read_parquet(source, filters=[('split', '==', 'test')])
    ids = hashlib.sha256('\n'.join(sorted(rows[C.case])).encode()).hexdigest()
    if len(rows) != TEST_CASES or ids != TEST_IDS_SHA256 or ids != manifest['partition_id_sha256']['test']:
        raise Refused('Test partition size or case-ID hash differs from the protocol')
    return rows


def score(root, partition, n_resamples=BOOTSTRAP['n_resamples']):
    """Aggregate metrics, bootstrap intervals and reference AP/ROC-AUC for one partition. Never returns rows."""
    import joblib
    from smartbpm.ml_bootstrap import bootstrap_ci
    from smartbpm.ml_evaluation import evaluate
    from smartbpm.ml_features import feature_matrix
    from smartbpm.ml_training import TARGET, predict_probability
    hashes, manifest, report = check_frozen(root)
    rows = partition_rows(root, partition, manifest)
    features, y = feature_matrix(rows), rows[TARGET].to_numpy()
    selected = joblib.load(Path(root) / MODELS / 'selected_model.joblib')
    p = predict_probability(selected, features)
    metrics = evaluate(y, p, DECISION_THRESHOLD)
    intervals = bootstrap_ci(y, p, DECISION_THRESHOLD, n_resamples=n_resamples, seed=BOOTSTRAP['seed'],
                             level=BOOTSTRAP['level'])
    references = {}
    for family, model in joblib.load(Path(root) / MODELS / 'models.joblib').items():
        reference = evaluate(y, predict_probability(model, features), DECISION_THRESHOLD)
        references[family] = {'average_precision': reference['average_precision'], 'roc_auc': reference['roc_auc']}
    return {'partition': partition, 'model': 'forest (selected_model.joblib)', 'decision_threshold': DECISION_THRESHOLD,
            'outcome_threshold_days': OUTCOME_THRESHOLD_DAYS, 'metrics': metrics, 'bootstrap': intervals,
            'references_threshold_free': references, 'hashes_checked': hashes, 'report': report}


def matches_stored_validation(result):
    forest = next(r for r in result['report']['comparison'] if r['family'] == 'forest')
    m = result['metrics']
    return (m['average_precision'] == forest['metrics_at_0_5']['average_precision']
            and m['roc_auc'] == forest['metrics_at_0_5']['roc_auc']
            and {k: m[k] for k in ('precision', 'recall', 'f1', 'confusion_matrix')}
            == {k: forest['tuned_metrics'][k] for k in ('precision', 'recall', 'f1', 'confusion_matrix')})


def git_commit(root):
    try:
        return subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def summary_lines(result):
    m, ci = result['metrics'], result['bootstrap']['intervals']
    lines = [f"{result['partition']}: {m['cases']} cases, prevalence {m['class_prevalence']:.4f}, threshold {DECISION_THRESHOLD}"]
    for name in ('average_precision', 'roc_auc', 'precision', 'recall', 'f1'):
        lines.append(f"  {name:18} {m[name]:.6f}  95% CI [{ci[name]['low']:.6f}, {ci[name]['high']:.6f}]")
    lines.append(f"  confusion matrix [[TN, FP], [FN, TP]] = {m['confusion_matrix']}")
    return lines


def main(argv=None, out=print, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--partition', choices=['test', 'validation'], default='test')
    parser.add_argument('--confirm-protocol', type=Path, default=PROTOCOL)
    parser.add_argument('--i-am-authorised', action='store_true')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--resamples', type=int, default=BOOTSTRAP['n_resamples'],
                        help='validation rehearsal only; the test run always uses the pre-registered 2000')
    args = parser.parse_args(argv)
    root = Path(root)
    try:
        if args.partition == 'test':
            output = args.output or root / OUTPUT.relative_to(ROOT)
            if not args.i_am_authorised:
                raise Refused('--i-am-authorised is required for the locked test partition')
            who, when = authorisation(args.confirm_protocol)
            if output.exists():
                raise Refused(f'{output} already exists: the locked test runs exactly once')
            if args.resamples != BOOTSTRAP['n_resamples']:
                raise Refused('The locked test uses the pre-registered 2000 bootstrap resamples')
        result = score(root, args.partition, args.resamples)
    except Refused as exc:
        out(f'REFUSED: {exc}. Nothing was read from the test partition and nothing was written.')
        return 2
    for line in summary_lines(result):
        out(line)
    record = {k: v for k, v in result.items() if k != 'report'}
    record.update(generated_at=datetime.now(timezone.utc).isoformat(timespec='seconds'), git_commit=git_commit(root),
                  test_evaluated=args.partition == 'test', protocol=str(args.confirm_protocol))
    if args.partition == 'validation':
        record['matches_stored_validation_metrics'] = matches_stored_validation(result)
        out('Matches the stored validation metrics: ' + str(record['matches_stored_validation_metrics']))
        if args.output:
            args.output.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
        return 0 if record['matches_stored_validation_metrics'] else 1
    record['authorised_by'], record['authorised_date'] = who, when
    output.parent.mkdir(parents=True, exist_ok=True)
    with open(output, 'x', encoding='utf-8') as handle:  # never overwrite: run once
        handle.write(json.dumps(record, indent=2) + '\n')
    out(f'Locked test result written to {output}. Report it unaltered; no changes may follow (protocol §4).')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
