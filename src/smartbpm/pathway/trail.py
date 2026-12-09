"""Decision trail of the two-stage workflow: append-only, hash-checked, in the recommendation SQLite store.

What is kept (one row per fact, never updated or deleted):
    ts_recommendations  every LLM-A recommendation as generated (content + provenance)
    ts_plans            every plan version (LLM-B, LLM-B revision, human edit) with its validator report
    ts_runs             every simulation result (preview on the earlier period, evaluation on the later period)
    ts_events           everything a reviewer or the workflow decided: text edits, fidelity scores, locks,
                        decisions, compile failures, rejections

Honesty rules enforced here (not only in the UI):
    * a plan can be simulated only after its fidelity has been scored (before any result was seen);
    * the later-period evaluation runs only on the locked plan version; at most one lock per recommendation;
    * a plan version created after an evaluation result exists is flagged post_hoc and never counts in arm results;
    * a final decision (accept / caution / reject after evaluation) needs an evaluation result.

The existing tables (generations, reviews, validation_attempts) are not touched.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import uuid

TRAIL_VERSION = 'two-stage-trail-1.0'
EVENT_KINDS = ('recommendation_edited', 'recommendation_rejected', 'compile_failed', 'fidelity_scored', 'locked',
               'decision', 'note')
DECISIONS = ('accept', 'accept_with_caution', 'reject', 'modify')
FINAL_DECISIONS = ('accept', 'accept_with_caution')
MODES = ('preview', 'evaluation')
MAX_TEXT = 2000


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, default=str)


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


class TrailError(ValueError):
    """A request that would break a workflow rule; the message is safe to show in the UI."""


def _immutable(table):
    return (f"CREATE TRIGGER IF NOT EXISTS {table}_no_update BEFORE UPDATE ON {table} "
            f"BEGIN SELECT RAISE(ABORT, 'Append-only table {table}'); END;"
            f"CREATE TRIGGER IF NOT EXISTS {table}_no_delete BEFORE DELETE ON {table} "
            f"BEGIN SELECT RAISE(ABORT, 'Append-only table {table}'); END;")


SCHEMA = f'''
CREATE TABLE IF NOT EXISTS ts_recommendations (
    rec_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, position INTEGER NOT NULL, created_at TEXT NOT NULL,
    package_id TEXT, content TEXT NOT NULL, provenance TEXT NOT NULL, content_hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ts_plans (
    rec_id TEXT NOT NULL, version INTEGER NOT NULL, parent_version INTEGER, created_by TEXT NOT NULL,
    created_at TEXT NOT NULL, post_hoc INTEGER NOT NULL, plan TEXT NOT NULL, validation TEXT NOT NULL,
    provenance TEXT NOT NULL, content_hash TEXT NOT NULL, PRIMARY KEY (rec_id, version));
CREATE TABLE IF NOT EXISTS ts_runs (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT, rec_id TEXT NOT NULL, version INTEGER NOT NULL,
    mode TEXT NOT NULL CHECK(mode IN ('preview','evaluation')), created_at TEXT NOT NULL,
    result TEXT NOT NULL, content_hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ts_events (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT, rec_id TEXT NOT NULL, version INTEGER,
    kind TEXT NOT NULL CHECK(kind IN {EVENT_KINDS!r}), payload TEXT NOT NULL, reviewer TEXT,
    created_at TEXT NOT NULL);
{_immutable('ts_recommendations')}
{_immutable('ts_plans')}
{_immutable('ts_runs')}
{_immutable('ts_events')}
'''


def _text(value, name, limit=MAX_TEXT, required=False):
    if not isinstance(value, str) or len(value) > limit:
        raise TrailError(f'{name} must be text of at most {limit} characters.')
    if required and not value.strip():
        raise TrailError(f'{name} is required.')
    return value.strip()


class DecisionTrail:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    # --- writing --------------------------------------------------------------------------------------------------
    def save_recommendations(self, recommendations, provenance, package_id=None):
        """Store one LLM-A answer; returns the new recommendation ids (TS-<run>-<n>)."""
        if not isinstance(recommendations, list):
            raise TrailError('recommendations must be a list.')
        run_id, created = uuid.uuid4().hex[:12], utc_now()      # one timestamp per answer keeps its order
        ids = []
        with self.connect() as db:
            for n, content in enumerate(recommendations, start=1):
                rec_id = f'TS-{run_id}-{n}'
                db.execute('INSERT INTO ts_recommendations VALUES(?,?,?,?,?,?,?,?)', (
                    rec_id, run_id, n, created, package_id, canonical(content), canonical(provenance),
                    digest([content, provenance])))
                ids.append(rec_id)
        return ids

    def _event(self, db, rec_id, kind, payload, version=None, reviewer=None):
        db.execute('INSERT INTO ts_events(rec_id,version,kind,payload,reviewer,created_at) VALUES(?,?,?,?,?,?)',
                   (rec_id, version, kind, canonical(payload), reviewer or None, utc_now()))

    def edit_recommendation(self, rec_id, content, reviewer=''):
        """A reviewer's edited text of the recommendation (the original stays stored unchanged)."""
        self._require_recommendation(rec_id)
        if self._rejected(rec_id):
            raise TrailError('This recommendation was rejected; it cannot be edited.')
        if not isinstance(content, dict) or not str(content.get('idea', '')).strip():
            raise TrailError('An edited recommendation needs at least an idea.')
        with self.connect() as db:
            self._event(db, rec_id, 'recommendation_edited', {'content': content},
                        reviewer=_text(reviewer, 'Reviewer', 100))

    def reject_recommendation(self, rec_id, reason, reviewer=''):
        """Checkpoint 1: the recommendation is not taken further (no plan needed)."""
        self._require_recommendation(rec_id)
        with self.connect() as db:
            self._event(db, rec_id, 'recommendation_rejected', {'reason': _text(reason, 'Reason', required=True)},
                        reviewer=_text(reviewer, 'Reviewer', 100))

    def record_compile_failure(self, rec_id, errors, details=None):
        self._require_recommendation(rec_id)
        with self.connect() as db:
            self._event(db, rec_id, 'compile_failed', {'errors': list(errors), 'details': details or {}})

    def add_plan(self, plan, validation, provenance=None):
        """Store the next plan version. Version must be 1 (first) or latest + 1 with parent = an existing version."""
        rec_id = plan.get('recommendation_id')
        self._require_recommendation(rec_id)
        if self._rejected(rec_id):
            raise TrailError('This recommendation was rejected; no new plan can be added.')
        versions = self._versions(rec_id)
        version, parent = plan.get('plan_version'), plan.get('parent_version')
        expected = (max(versions) + 1) if versions else 1
        if version != expected:
            raise TrailError(f'Next plan version must be {expected}, got {version}.')
        if version > 1 and parent not in versions:
            raise TrailError('A revised plan must name an existing parent version.')
        post_hoc = int(self._has_evaluation(rec_id))
        with self.connect() as db:
            db.execute('INSERT INTO ts_plans VALUES(?,?,?,?,?,?,?,?,?,?)', (
                rec_id, version, parent, plan.get('created_by', ''), utc_now(), post_hoc, canonical(plan),
                canonical(validation), canonical(provenance or {}), digest([plan, validation, provenance or {}])))
        return {'version': version, 'post_hoc': bool(post_hoc)}

    def add_compile_result(self, rec_id, result):
        """Store what LLM-B returned (`compiler.CompileResult`): its last plan with the validator report and the
        planning provenance (tool calls, repairs, every attempted version), or a compile failure without a plan."""
        provenance = {**(result.provenance or {}), 'tool_calls': result.tool_calls, 'repairs': result.repairs,
                      'model_calls': result.model_calls, 'attempts': result.versions, 'errors': result.errors}
        if result.plan is None:
            self.record_compile_failure(rec_id, result.errors or ['No plan was returned.'], provenance)
            return None
        if result.plan.get('recommendation_id') != rec_id:
            raise TrailError('The plan belongs to a different recommendation.')
        return self.add_plan(result.plan, result.report or {}, provenance)

    def score_fidelity(self, rec_id, version, score, comment='', reviewer=''):
        """Checkpoint 2: how faithfully the plan implements the recommendation (1-5), scored before any result."""
        self._require_plan(rec_id, version)
        if type(score) is not int or not 1 <= score <= 5:
            raise TrailError('Fidelity score must be a whole number from 1 to 5.')
        if self._runs(rec_id, version):
            raise TrailError('Fidelity must be scored before a simulation result of this version is shown.')
        with self.connect() as db:
            self._event(db, rec_id, 'fidelity_scored', {'score': score, 'comment': _text(comment, 'Comment')},
                        version, _text(reviewer, 'Reviewer', 100))

    def lock(self, rec_id, version, reviewer=''):
        """Freeze one plan version for the later-period evaluation (at most one lock per recommendation)."""
        plan = self._require_plan(rec_id, version)
        if not plan['validation'].get('valid'):
            raise TrailError('Only a plan that passed validation can be locked.')
        if self.fidelity(rec_id, version) is None:
            raise TrailError('Score the plan fidelity before locking it.')
        if self.locked_version(rec_id) is not None:
            raise TrailError(f'Version {self.locked_version(rec_id)} is already locked for this recommendation.')
        with self.connect() as db:
            self._event(db, rec_id, 'locked', {'plan_hash': plan['content_hash']}, version,
                        _text(reviewer, 'Reviewer', 100))

    def record_run(self, rec_id, version, mode, result):
        """Store a simulation result. Preview needs a fidelity score; evaluation needs the locked version."""
        self._require_plan(rec_id, version)
        if mode not in MODES:
            raise TrailError("mode must be 'preview' or 'evaluation'.")
        if self.fidelity(rec_id, version) is None:
            raise TrailError('Score the plan fidelity before running a simulation.')
        if mode == 'evaluation':
            if self.locked_version(rec_id) != version:
                raise TrailError('The later-period evaluation runs only on the locked plan version.')
            if self._has_evaluation(rec_id):
                raise TrailError('This recommendation already has its evaluation result.')
        with self.connect() as db:
            db.execute('INSERT INTO ts_runs(rec_id,version,mode,created_at,result,content_hash) VALUES(?,?,?,?,?,?)',
                       (rec_id, version, mode, utc_now(), canonical(result), digest(result)))

    def decide(self, rec_id, version, decision, notes='', reviewer=''):
        """Checkpoint 3: accept, accept with caution, reject, or modify (go back to plan review)."""
        self._require_plan(rec_id, version)
        if decision not in DECISIONS:
            raise TrailError(f'Decision must be one of {", ".join(DECISIONS)}.')
        if decision in FINAL_DECISIONS and not self._has_evaluation(rec_id, version):
            raise TrailError('Accepting needs the later-period evaluation result of this version.')
        notes = _text(notes, 'Notes', required=decision != 'modify')
        with self.connect() as db:
            self._event(db, rec_id, 'decision', {'decision': decision, 'notes': notes,
                                                 'after_evaluation': self._has_evaluation(rec_id)},
                        version, _text(reviewer, 'Reviewer', 100))

    # --- reading --------------------------------------------------------------------------------------------------
    def _rows(self, sql, args=()):
        with self.connect() as db:
            return [dict(r) for r in db.execute(sql, args).fetchall()]

    def _require_recommendation(self, rec_id):
        rows = self._rows('SELECT * FROM ts_recommendations WHERE rec_id=?', (rec_id,))
        if not rows:
            raise TrailError('Unknown recommendation.')
        return self._decode_recommendation(rows[0])

    def _require_plan(self, rec_id, version):
        rows = self._rows('SELECT * FROM ts_plans WHERE rec_id=? AND version=?', (rec_id, version))
        if not rows:
            raise TrailError('Unknown plan version.')
        return self._decode_plan(rows[0])

    def _decode_recommendation(self, row):
        row = dict(row, content=json.loads(row['content']), provenance=json.loads(row['provenance']))
        if digest([row['content'], row['provenance']]) != row['content_hash']:
            raise ValueError('Stored recommendation integrity failure')
        return row

    def _decode_plan(self, row):
        row = dict(row, plan=json.loads(row['plan']), validation=json.loads(row['validation']),
                   provenance=json.loads(row['provenance']), post_hoc=bool(row['post_hoc']))
        if digest([row['plan'], row['validation'], row['provenance']]) != row['content_hash']:
            raise ValueError('Stored plan integrity failure')
        return row

    def _decode_run(self, row):
        row = dict(row, result=json.loads(row['result']))
        if digest(row['result']) != row['content_hash']:
            raise ValueError('Stored simulation result integrity failure')
        return row

    def _versions(self, rec_id):
        return [r['version'] for r in self._rows('SELECT version FROM ts_plans WHERE rec_id=?', (rec_id,))]

    def _runs(self, rec_id, version=None):
        sql, args = 'SELECT * FROM ts_runs WHERE rec_id=?', [rec_id]
        if version is not None:
            sql, args = sql + ' AND version=?', args + [version]
        return [self._decode_run(r) for r in self._rows(sql + ' ORDER BY sequence', tuple(args))]

    def _has_evaluation(self, rec_id, version=None):
        return any(r['mode'] == 'evaluation' for r in self._runs(rec_id, version))

    def _events(self, rec_id, kind=None):
        sql, args = 'SELECT * FROM ts_events WHERE rec_id=?', [rec_id]
        if kind:
            sql, args = sql + ' AND kind=?', args + [kind]
        return [dict(r, payload=json.loads(r['payload'])) for r in self._rows(sql + ' ORDER BY sequence', tuple(args))]

    def _rejected(self, rec_id):
        return bool(self._events(rec_id, 'recommendation_rejected'))

    def fidelity(self, rec_id, version):
        scores = [e for e in self._events(rec_id, 'fidelity_scored') if e['version'] == version]
        return scores[-1]['payload']['score'] if scores else None

    def locked_version(self, rec_id):
        locks = self._events(rec_id, 'locked')
        return locks[0]['version'] if locks else None

    def current_content(self, rec_id):
        """The recommendation text the planner should use: the latest reviewer edit, else the original."""
        edits = self._events(rec_id, 'recommendation_edited')
        return edits[-1]['payload']['content'] if edits else self._require_recommendation(rec_id)['content']

    def status(self, rec_id):
        """One-word stage of a recommendation for lists and the UI."""
        if self._rejected(rec_id):
            return 'rejected'
        decisions = self._events(rec_id, 'decision')
        final = [d for d in decisions if d['payload']['decision'] != 'modify']
        if final:
            return final[-1]['payload']['decision'] if final[-1]['payload']['decision'] != 'reject' else 'rejected'
        if self._has_evaluation(rec_id):
            return 'evaluated'
        if self.locked_version(rec_id) is not None:
            return 'locked'
        if self._versions(rec_id):
            return 'plan_review'
        if self._events(rec_id, 'compile_failed'):
            return 'compile_failed'
        return 'new'

    def recommendations(self):
        rows = self._rows('SELECT * FROM ts_recommendations ORDER BY created_at DESC, position')
        return [dict(self._decode_recommendation(r), status=self.status(r['rec_id'])) for r in rows]

    def trail(self, rec_id):
        """Everything about one recommendation, in order: text, edits, plan versions with checks, runs, decisions."""
        record = self._require_recommendation(rec_id)
        plans = [self._decode_plan(r) for r in self._rows('SELECT * FROM ts_plans WHERE rec_id=? ORDER BY version',
                                                           (rec_id,))]
        for plan in plans:
            plan['fidelity'] = self.fidelity(rec_id, plan['version'])
            plan['runs'] = self._runs(rec_id, plan['version'])
        return {'recommendation': record, 'current_content': self.current_content(rec_id), 'plans': plans,
                'locked_version': self.locked_version(rec_id), 'events': self._events(rec_id),
                'status': self.status(rec_id), 'version': TRAIL_VERSION}

    def arm_results(self):
        """Evaluation view: one row per recommendation with its locked, non-post-hoc evaluation (or why not)."""
        rows, post_hoc = [], []
        for record in self.recommendations():
            rec_id = record['rec_id']
            entry = {'rec_id': rec_id, 'title': record['content'].get('title'), 'status': record['status'],
                     'locked_version': self.locked_version(rec_id), 'evaluation': None, 'plan': None,
                     'fidelity': None, 'decision': None}
            if entry['locked_version'] is not None:
                plan = self._require_plan(rec_id, entry['locked_version'])
                evaluation = [r for r in self._runs(rec_id, entry['locked_version']) if r['mode'] == 'evaluation']
                entry.update(plan=plan['plan'], validation=plan['validation'],
                             fidelity=self.fidelity(rec_id, entry['locked_version']),
                             evaluation=evaluation[0]['result'] if evaluation else None)
            decisions = self._events(rec_id, 'decision')
            entry['decision'] = decisions[-1]['payload']['decision'] if decisions else None
            rows.append(entry)
            for plan in self._rows('SELECT rec_id, version FROM ts_plans WHERE rec_id=? AND post_hoc=1', (rec_id,)):
                post_hoc.append(plan)
        return {'results': rows, 'post_hoc_versions': post_hoc, 'version': TRAIL_VERSION}
