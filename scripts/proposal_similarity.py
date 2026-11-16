"""Text similarity of the valid PRIMARY proposals of one prompt version - for the evaluation report only.

    .\\.venv\\Scripts\\python.exe scripts/proposal_similarity.py --prompt-version 2.2   # pilot 2 (copy-like answers)
    .\\.venv\\Scripts\\python.exe scripts/proposal_similarity.py                        # current prompt (v2.3)

Writes outputs/eval/similarity_v<version>.json and prints a Markdown table. Similarity never affects validity.
Measures (smartbpm.eval_similarity): difflib ratio and token-set overlap on normalised prose, with the proposal's own
activity names replaced by a placeholder.
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))


def proposals(manifest_path):
    manifest = json.loads(Path(manifest_path).read_text(encoding='utf-8'))
    found = []
    for attempt in manifest['primary_comparison']:
        if attempt['status'] != 'valid_stored':
            continue
        raw = json.loads((ROOT / attempt['raw_response_path']).read_text(encoding='utf-8'))
        for rec in json.loads(raw['raw_response']['content'])['recommendations']:
            found.append({'selection_id': attempt['selection_id'], 'arm': attempt['arm'], 'rec': rec})
    return manifest['prompt_version'], found


def markdown(report, version):
    lines = [f'**Similarity of valid primary proposals, prompt v{version}** (1.00 = identical after normalisation).', '',
             '| Between arms (same selection) | difflib ratio | token overlap |', '|---|---:|---:|']
    lines += [f"| {r['selection_id']} | {r['ratio']:.2f} | {r['jaccard']:.2f} |" for r in report['between_arms']]
    for arm, rows in report['between_selections'].items():
        values = [r['ratio'] for r in rows]
        if values:
            lines.append(f'| Between selections within {arm} (mean of {len(values)} pairs) | '
                         f'{sum(values) / len(values):.2f} | {sum(r["jaccard"] for r in rows) / len(rows):.2f} |')
    flagged = report.get('near_duplicate_of_previous_example', 0)
    lines += ['', f"Near-duplicates of the v2.2 prompt example (similarity >= 0.90, report only): {flagged} of "
                  f"{report.get('proposals', 0)} valid proposals."]
    return '\n'.join(lines)


def main(argv=None, out=print):
    from smartbpm.eval_similarity import near_duplicate_flags, similarity_report
    from smartbpm.recommendation_llm import PROMPT_VERSION
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--prompt-version', default=PROMPT_VERSION)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args(argv)
    manifest = ROOT / f'outputs/eval/attempts_manifest_v{args.prompt_version}.json'
    if not manifest.exists():
        out(f'No manifest for prompt v{args.prompt_version} yet ({manifest.name}). Nothing to compare.')
        return 1
    version, found = proposals(manifest)
    report = similarity_report(found)
    report['prompt_version'] = version
    report['proposals'] = len(found)
    report['near_duplicate_of_previous_example'] = sum(bool(near_duplicate_flags(p['rec'])) for p in found)
    path = args.out or ROOT / f'outputs/eval/similarity_v{version}.json'
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    out(markdown(report, version))
    out(f'\nWritten to {path}')
    return 0


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='backslashreplace')
    raise SystemExit(main())
