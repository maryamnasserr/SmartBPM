"""Read-only helpers that let the AI Recommendations page show evaluation results (eval database only).

The eval ledger (`eval_attempts`, written by scripts/evaluate_rag.py) lives in the evaluation review database.
Invalid answers are never stored as generations, so they can never be reviewed or approved; this module only
displays them with their recorded failure reasons. Nothing here writes to any database.
"""
import json
from pathlib import Path
import re
import sqlite3

EVIDENCE_ID = re.compile(r'EV-[0-9a-f]{20}')


def abstention_flags(reason):
    """Review flags for an abstention reason (pilot v2.1: an abstention quoted the very finding a proposal would cite)."""
    ids = sorted(set(EVIDENCE_ID.findall(str(reason or ''))))
    return [f'abstention quotes finding ID(s) {ids}: check that no selected finding supports a change'] if ids else []


def ledger_attempts(db_path):
    """All eval_attempts rows, oldest first; [] when the database has no ledger (e.g. the production database)."""
    path = Path(db_path)
    if not path.exists():
        return []
    db = sqlite3.connect(f'file:{path.as_posix()}?mode=ro', uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='eval_attempts'").fetchone():
            return []
        rows = db.execute('SELECT * FROM eval_attempts ORDER BY sequence').fetchall()
    finally:
        db.close()
    return [dict(row, failure_reasons=json.loads(row['failure_reasons'])) for row in rows]


def proposal_summary(content):
    """Intervention, transition/activity and scenario sizes of a raw answer, or None when it holds no proposal."""
    try:
        output = json.loads(content)
        rec = output['recommendations'][0]
    except (TypeError, ValueError, KeyError, IndexError):
        return None
    gap = rec.get('intervention_type') == 'observed_gap_scale_adjustment'
    activities = rec.get('affected_activities') or []
    return {'intervention_type': rec.get('intervention_type'),
            'transition_or_activity': ' → '.join(activities) if gap else rec.get('target_activity'),
            'relative_change': [s.get('relative_change') for s in rec.get('proposed_scenarios') or []],
            'source_citations': [c.get('passage_id') for c in rec.get('source_citations') or []]}


def invalid_attempts(db_path, root, prompt_version):
    """Invalid answers under `prompt_version` with their failure reasons and a summary of what they proposed."""
    rows = []
    for attempt in ledger_attempts(db_path):
        if attempt['status'] != 'invalid_output' or attempt['prompt_version'] != prompt_version:
            continue
        raw_path = Path(attempt['raw_response_path'])
        raw_path = raw_path if raw_path.is_absolute() else Path(root) / raw_path
        summary = None
        try:
            record = json.loads(raw_path.read_text(encoding='utf-8'))
            summary = proposal_summary((record.get('raw_response') or {}).get('content'))
        except (OSError, ValueError):
            pass
        rows.append({**{k: attempt[k] for k in ('selection_id', 'arm', 'attempt_number', 'role', 'created_at',
                                                'failure_reasons', 'raw_response_path')},
                     'proposal': summary})
    return rows


def pilot_attempt_count(db_path, prompt_version):
    return sum(a['prompt_version'] != prompt_version for a in ledger_attempts(db_path))
