"""S7: decision trail (append-only, hash-checked) and the honesty rules of the two-stage workflow."""
import sqlite3

import pytest

from smartbpm.pathway.trail import DecisionTrail, TrailError

REC = {'title': 'Pre-submission validation', 'idea': 'Validate the form before submission.',
       'process_change': 'Fewer resubmissions.'}
PROVENANCE = {'stage': 'llm_a', 'prompt_version': '4.1', 'model': 'gpt-6-luna'}
VALID = {'valid': True, 'outcome_class': 'partly_executable', 'errors': [], 'warnings': []}
INVALID = {'valid': False, 'outcome_class': 'invalid', 'errors': [{'code': 'unknown_activity'}], 'warnings': []}
RESULT = {'mode': 'preview', 'points': [{'label': 'as stated', 'affected_cases': 289}]}


def plan(rec_id, version=1, parent=None, created_by='llm_b'):
    return {'recommendation_id': rec_id, 'plan_version': version, 'parent_version': parent,
            'created_by': created_by, 'steps': [{'op': 'CUT_LOOP', 'activity': 'A', 'share': .5}]}


@pytest.fixture
def trail(tmp_path):
    return DecisionTrail(tmp_path / 'recommendations.sqlite3')


@pytest.fixture
def rec(trail):
    return trail.save_recommendations([REC, dict(REC, title='Second idea')], PROVENANCE, package_id='pkg-1')[0]


def test_full_path_from_recommendation_to_accepted_evaluation(trail, rec):
    assert trail.status(rec) == 'new'
    trail.add_plan(plan(rec), VALID, {'model': 'gpt-6-luna'})
    assert trail.status(rec) == 'plan_review'
    trail.score_fidelity(rec, 1, 4, 'Loop cut matches the idea; validation step outside the log.', 'Maryam')
    trail.record_run(rec, 1, 'preview', RESULT)
    trail.lock(rec, 1, 'Maryam')
    assert trail.status(rec) == 'locked'
    trail.record_run(rec, 1, 'evaluation', dict(RESULT, mode='evaluation'))
    assert trail.status(rec) == 'evaluated'
    trail.decide(rec, 1, 'accept_with_caution', 'Helps only if at least a third of resubmissions are prevented.',
                 'Maryam')
    assert trail.status(rec) == 'accept_with_caution'
    full = trail.trail(rec)
    assert [p['version'] for p in full['plans']] == [1] and full['plans'][0]['fidelity'] == 4
    assert [r['mode'] for r in full['plans'][0]['runs']] == ['preview', 'evaluation']
    assert [e['kind'] for e in full['events']] == ['fidelity_scored', 'locked', 'decision']
    arm = trail.arm_results()
    row = next(r for r in arm['results'] if r['rec_id'] == rec)
    assert row['locked_version'] == 1 and row['evaluation']['mode'] == 'evaluation' and row['fidelity'] == 4
    assert arm['post_hoc_versions'] == []


def test_no_simulation_before_fidelity_and_no_fidelity_after_results(trail, rec):
    trail.add_plan(plan(rec), VALID)
    with pytest.raises(TrailError, match='fidelity'):
        trail.record_run(rec, 1, 'preview', RESULT)
    trail.score_fidelity(rec, 1, 3)
    trail.record_run(rec, 1, 'preview', RESULT)
    with pytest.raises(TrailError, match='before a simulation result'):
        trail.score_fidelity(rec, 1, 5)


def test_evaluation_only_on_the_single_locked_version(trail, rec):
    trail.add_plan(plan(rec), VALID)
    trail.score_fidelity(rec, 1, 4)
    with pytest.raises(TrailError, match='locked plan version'):
        trail.record_run(rec, 1, 'evaluation', RESULT)
    trail.add_plan(plan(rec, 2, 1, 'human_edit'), VALID)
    trail.score_fidelity(rec, 2, 5)
    trail.lock(rec, 2)
    with pytest.raises(TrailError, match='already locked'):
        trail.lock(rec, 1)
    with pytest.raises(TrailError, match='locked plan version'):
        trail.record_run(rec, 1, 'evaluation', RESULT)
    trail.record_run(rec, 2, 'evaluation', RESULT)
    with pytest.raises(TrailError, match='already has its evaluation'):
        trail.record_run(rec, 2, 'evaluation', RESULT)


def test_invalid_or_unscored_plans_cannot_be_locked(trail, rec):
    trail.add_plan(plan(rec), INVALID)
    trail.score_fidelity(rec, 1, 2)
    with pytest.raises(TrailError, match='passed validation'):
        trail.lock(rec, 1)
    trail.add_plan(plan(rec, 2, 1, 'llm_b_revision'), VALID)
    with pytest.raises(TrailError, match='fidelity'):
        trail.lock(rec, 2)


def test_versions_must_follow_in_order_with_a_real_parent(trail, rec):
    with pytest.raises(TrailError, match='must be 1'):
        trail.add_plan(plan(rec, 2, 1), VALID)
    trail.add_plan(plan(rec), VALID)
    with pytest.raises(TrailError, match='parent'):
        trail.add_plan(plan(rec, 2, 7), VALID)
    with pytest.raises(TrailError, match='Unknown recommendation'):
        trail.add_plan(plan('TS-nope-1'), VALID)


def test_changes_after_the_evaluation_are_flagged_post_hoc(trail, rec):
    trail.add_plan(plan(rec), VALID)
    trail.score_fidelity(rec, 1, 4)
    trail.lock(rec, 1)
    trail.record_run(rec, 1, 'evaluation', RESULT)
    trail.decide(rec, 1, 'modify')
    added = trail.add_plan(plan(rec, 2, 1, 'human_edit'), VALID)
    assert added == {'version': 2, 'post_hoc': True}
    arm = trail.arm_results()
    assert arm['post_hoc_versions'] == [{'rec_id': rec, 'version': 2}]
    assert next(r for r in arm['results'] if r['rec_id'] == rec)['locked_version'] == 1


def test_decisions_need_an_evaluation_to_accept_and_notes(trail, rec):
    trail.add_plan(plan(rec), VALID)
    with pytest.raises(TrailError, match='evaluation result'):
        trail.decide(rec, 1, 'accept', 'looks good')
    with pytest.raises(TrailError, match='required'):
        trail.decide(rec, 1, 'reject', '  ')
    with pytest.raises(TrailError, match='one of'):
        trail.decide(rec, 1, 'maybe', 'x')
    trail.decide(rec, 1, 'reject', 'The plan removes a control the owner needs.')
    assert trail.status(rec) == 'rejected'


def test_checkpoint_1_edit_and_reject_the_recommendation(trail, rec):
    assert [r['rec_id'] for r in trail.recommendations()][0] == rec          # ideas keep their order
    assert trail.current_content(rec) == REC
    edited = dict(REC, idea='Validate only attachments before submission.')
    trail.edit_recommendation(rec, edited, 'Maryam')
    assert trail.current_content(rec) == edited
    assert trail.trail(rec)['recommendation']['content'] == REC                  # original kept
    second = trail.recommendations()[1]['rec_id']
    trail.reject_recommendation(second, 'Same mechanism as the first idea.', 'Maryam')
    assert trail.status(second) == 'rejected'
    with pytest.raises(TrailError, match='rejected'):
        trail.add_plan(plan(second), VALID)
    with pytest.raises(TrailError, match='idea'):
        trail.edit_recommendation(rec, {'idea': ' '})


def test_compile_failures_are_recorded(trail, rec):
    trail.record_compile_failure(rec, ['still invalid after 2 repairs'], {'repairs': 2})
    assert trail.status(rec) == 'compile_failed'
    assert trail.trail(rec)['events'][0]['payload']['errors'] == ['still invalid after 2 repairs']


def test_tables_are_append_only_and_tampering_is_detected(trail, rec):
    trail.add_plan(plan(rec), VALID)
    trail.score_fidelity(rec, 1, 4)                      # every table has a row, so every trigger can fire
    trail.record_run(rec, 1, 'preview', RESULT)
    db = sqlite3.connect(trail.path)
    for sql in ("UPDATE ts_plans SET plan='{}'", "DELETE FROM ts_recommendations",
                "UPDATE ts_events SET kind='note'", "DELETE FROM ts_runs"):
        with pytest.raises(sqlite3.DatabaseError, match='Append-only'):
            db.execute(sql)
    db.execute('DROP TRIGGER ts_plans_no_update')                               # a deliberate tamper
    db.execute("UPDATE ts_plans SET plan='{\"steps\": []}'")
    db.commit()
    db.close()
    with pytest.raises(ValueError, match='integrity'):
        trail.trail(rec)


def test_existing_recommendation_tables_are_not_touched(tmp_path):
    path = tmp_path / 'recommendations.sqlite3'
    db = sqlite3.connect(path)
    db.execute('CREATE TABLE generations (generation_id TEXT PRIMARY KEY)')
    db.execute("INSERT INTO generations VALUES ('GEN-1')")
    db.commit()
    db.close()
    DecisionTrail(path).save_recommendations([REC], PROVENANCE)
    db = sqlite3.connect(path)
    assert db.execute('SELECT generation_id FROM generations').fetchall() == [('GEN-1',)]
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    db.close()
    assert {'generations', 'ts_recommendations', 'ts_plans', 'ts_runs', 'ts_events'} <= tables


def test_compile_results_are_stored_as_plans_or_failures(trail, rec):
    from types import SimpleNamespace
    ok = SimpleNamespace(plan=plan(rec), report=VALID, provenance={'model': 'gpt-6-luna'}, repairs=1,
                         tool_calls=[{'tool': 'loop_stats'}], model_calls=3, versions=[{'plan': None}], errors=[])
    assert trail.add_compile_result(rec, ok) == {'version': 1, 'post_hoc': False}
    stored = trail.trail(rec)['plans'][0]
    assert stored['provenance']['repairs'] == 1 and stored['provenance']['tool_calls'] == [{'tool': 'loop_stats'}]
    other = trail.recommendations()[1]['rec_id']
    failed = SimpleNamespace(plan=None, report=None, provenance={}, repairs=2, tool_calls=[], model_calls=3,
                             versions=[], errors=['still invalid'])
    assert trail.add_compile_result(other, failed) is None and trail.status(other) == 'compile_failed'
    with pytest.raises(TrailError, match='different recommendation'):
        trail.add_compile_result(other, ok)
