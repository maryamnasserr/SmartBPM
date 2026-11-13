"""Local transactional persistence. Immutable generation content, separate review events."""
from datetime import datetime, timezone
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import uuid

from smartbpm.recommendation_evidence import canonical, fingerprint, validate_package
from smartbpm.recommendation_validation import validate_output


def utc_now():
    return datetime.now(timezone.utc).isoformat()


class RecommendationRepository:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS generations (
                    generation_id TEXT PRIMARY KEY, request_key TEXT UNIQUE NOT NULL,
                    created_at TEXT NOT NULL, package TEXT NOT NULL, output TEXT NOT NULL,
                    metadata TEXT NOT NULL, content_hash TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS reviews (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT, recommendation_id TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected')),
                    notes TEXT NOT NULL, created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS validation_attempts (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT, request_key TEXT NOT NULL,
                    passed INTEGER NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL);
                CREATE TRIGGER IF NOT EXISTS immutable_generations
                    BEFORE UPDATE ON generations BEGIN SELECT RAISE(ABORT, 'Immutable generation'); END;
            ''')
            # Additive migration: reviews recorded before reviewer names keep NULL (shown as legacy approvals).
            if 'reviewer' not in [row[1] for row in db.execute('PRAGMA table_info(reviews)')]:
                db.execute('ALTER TABLE reviews ADD COLUMN reviewer TEXT')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def log_validation(self, request_key, passed, reason):
        with self.connect() as db:
            db.execute('INSERT INTO validation_attempts(request_key,passed,reason,created_at) VALUES(?,?,?,?)',
                       (request_key, int(passed), reason, utc_now()))

    def by_request(self, request_key):
        with self.connect() as db:
            row = db.execute('SELECT * FROM generations WHERE request_key=?', (request_key,)).fetchone()
        return self._decode(row) if row else None

    def _decode(self, row):
        item = dict(row)
        for key in ('package', 'output', 'metadata'):
            item[key] = json.loads(item[key])
        if fingerprint([item['package'], item['output'], item['metadata']]) != item['content_hash']:
            raise ValueError('Stored recommendation content integrity failure')
        validate_package(item['package'])
        validate_output(canonical(item['output']), item['package'], maximum=3, rag=item['metadata'].get('rag'))
        return item

    def save(self, request_key, package, output, metadata):
        validate_package(package)
        validate_output(canonical(output), package, maximum=3, rag=metadata.get('rag'))
        identifier = 'GEN-' + uuid.uuid4().hex
        content_hash = fingerprint([package, output, metadata])
        with self.connect() as db:
            db.execute('INSERT OR IGNORE INTO generations VALUES(?,?,?,?,?,?,?)', (
                identifier, request_key, utc_now(), canonical(package), canonical(output),
                canonical(metadata), content_hash))
        return self.by_request(request_key)

    def generations(self):
        with self.connect() as db:
            rows = db.execute('SELECT * FROM generations ORDER BY created_at DESC').fetchall()
        return [self._decode(row) for row in rows]

    def recommendations(self):
        with self.connect() as db:
            reviews = db.execute('SELECT * FROM reviews ORDER BY sequence').fetchall()
        history = {}
        for review in reviews:
            history.setdefault(review['recommendation_id'], []).append(dict(review))
        result = []
        for generation in self.generations():
            evidence = {e['evidence_id']: e for e in generation['package']['evidence']}
            for index, rec in enumerate(generation['output']['recommendations']):
                rid = generation['generation_id'] + '-REC-' + str(index + 1)
                cited = [evidence[eid] for eid in rec['evidence_ids']]
                review = history.get(rid, [])
                latest = review[-1] if review else None
                result.append(dict(recommendation_id=rid, content=rec,
                    # Observed facts are attached verbatim, never composed by an LLM.
                    observed_problem=[{'evidence_id': e['evidence_id'], 'kind': e['kind'], 'facts': e['facts']} for e in cited],
                    evidence_provenance=cited, generation=generation,
                    review_status=review[-1]['status'] if review else 'pending',
                    review_notes=review[-1]['notes'] if review else '', review_history=review,
                    reviewer=(latest.get('reviewer') or '') if latest else '',
                    # Approved before reviewer names were recorded (e.g. "approved in chat"): needs a re-review.
                    legacy_approval=bool(latest and latest['status'] == 'approved' and not (latest.get('reviewer') or '').strip()),
                    simulation_ready=False, semantic_review_required=True))
        return result

    def review(self, recommendation_id, status, notes, reviewer=''):
        if status not in ('approved', 'rejected', 'pending') or not isinstance(notes, str) or len(notes) > 2000:
            raise ValueError('Invalid review status or notes')
        if not isinstance(reviewer, str) or len(reviewer.strip()) > 100:
            raise ValueError('Reviewer name must be text of at most 100 characters')
        record = next((r for r in self.recommendations() if r['recommendation_id'] == recommendation_id), None)
        if record is None:
            raise ValueError('Unknown recommendation')
        if status == 'approved':
            from smartbpm import interventions_catalog as catalogue
            kind = record['content']['intervention_type']
            if kind not in catalogue.CATALOGUE:
                raise ValueError('This intervention is unsupported for simulation; keep pending or reject it')
            item = catalogue.entry(kind)
            supporting = [e for e in record['evidence_provenance'] if e['kind'] == item['evidence_kind']
                          and e['facts'].get(item['evidence_target_field']) == record['content']['target_activity']]
            problem = 'Simulation approval requires exactly one binding finding; unsupported' if len(supporting) != 1                 else catalogue.binding_problem(kind, supporting[0])
            if problem:
                raise ValueError(problem)
        if status == 'approved' and not notes.strip():
            raise ValueError('Approval requires notes confirming evidence, assumptions and feasibility were reviewed')
        with self.connect() as db:
            db.execute('INSERT INTO reviews(recommendation_id,status,notes,created_at,reviewer) VALUES(?,?,?,?,?)',
                       (recommendation_id, status, notes.strip(), utc_now(), reviewer.strip() or None))

    def export_approved(self, allow_mock=False):
        records = []
        for item in self.recommendations():
            if item['review_status'] != 'approved':
                continue
            mock = item['generation']['metadata']['mock']
            if mock and not allow_mock:
                continue
            rec = item['content']
            parameter, kind = ('repeated_activity_probability', 'repetition') if rec['intervention_type'] == 'repeat_probability_adjustment' else ('observed_gap_hours', 'observed_gap')
            bindings = [e for e in item['evidence_provenance'] if e['kind'] == kind and
                        rec['target_activity'] in e['activities']]
            binding = next(e for e in bindings if kind != 'observed_gap' or e['facts']['target'] == rec['target_activity'])
            records.append(dict(recommendation_id=item['recommendation_id'], **rec,
                observed_problem=item['observed_problem'], evidence_provenance=item['evidence_provenance'],
                review_status='approved', review_notes=item['review_notes'], review_history=item['review_history'],
                scenario_binding={'evidence_id': binding['evidence_id'], 'source': binding['facts'].get('source'),
                    'target': rec['target_activity'], 'parameter': parameter,
                    'baseline_observed_gap_hours': binding['facts'].get('median_hours'),
                    'baseline_repeated_case_fraction': (binding['facts']['cases'] / binding['facts']['cohort_cases']) if kind == 'repetition' else None,
                    'interpretation': 'Descriptive baseline only; future engine must validate units, mappings and feasibility'},
                evidence_package_id=item['generation']['package']['package_id'],
                content_hash=item['generation']['content_hash'], mock=mock, simulation_ready=False,
                generation_metadata=item['generation']['metadata']))
        result = dict(schema_version='1.0', purpose='Approved recommendation export. Contains no simulation results; executable support is decided per engine when a scenario runs in Simulation & Comparison.',
            simulation_implemented=False, contains_mock=any(r['mock'] for r in records), recommendations=records)
        from jsonschema import Draft202012Validator
        schema = json.loads((Path(__file__).parent/'schemas/simulation-handoff-v1.json').read_text())
        if list(Draft202012Validator(schema).iter_errors(result)):
            raise ValueError('Simulation handoff schema validation failed')
        return result
