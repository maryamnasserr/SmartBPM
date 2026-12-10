"""AI Recommendations · Two-stage recommendations (LLM-A ideas -> LLM-B plans -> replay -> human decision).

Three human checkpoints, enforced by `pathway.trail` (not only by this page):
  1. idea:   plan it, edit its text, or reject it
  2. plan:   score fidelity BEFORE any result -> edit / ask LLM-B to revise / preview (earlier period) -> lock
  3. result: the locked plan is evaluated once on the later period -> accept / caution / reject / modify (post-hoc)

Test hooks (AppTest): st.session_state may hold 'ts_context' (TwoStageContext), 'ts_client' (an LLM client),
'ts_trail_path' and 'ts_package' (an evidence package); otherwise they are built from the verified data.
"""
from dataclasses import dataclass, field
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from smartbpm import ui_components as ui
from smartbpm.pathway.review import (CLASS_LABELS, DECISION_LABELS, STATUS_LABELS, assumption_rows, human_edit,
                                     issue_lines, parse_values, path_text, plain_step, result_rows, result_summary,
                                     selector_text)
from smartbpm.pathway.trail import DecisionTrail, TrailError
from smartbpm.pathway.validator import MAGNITUDE_FIELDS, validate_plan

TRAIL_FILE = 'outputs/recommendations/two_stage_trail.sqlite3'   # own file: the v1 store is never touched
PROBLEM_KINDS = ('repetition', 'observed_gap')
CONTEXT_KINDS = ('historical_summary',)
LLM_B_BUDGET = 14
PREVIEW_REPLICATIONS = 200


@dataclass
class TwoStageContext:
    earlier: pd.DataFrame = field(repr=False)
    later: pd.DataFrame = field(repr=False)
    case_attributes: pd.DataFrame | None = field(default=None, repr=False)
    ml_flagged: list | None = None
    cutoff: str = ''
    n_min: int = 30
    preview_replications: int = PREVIEW_REPLICATIONS
    evaluation_replications: int | None = None      # None -> protocol default (replay_parameters)
    _profile: object = field(default=None, repr=False)

    @property
    def profile(self):
        if self._profile is None:
            from smartbpm.pathway.profile import LogProfile
            self._profile = LogProfile.from_traces(self.earlier, case_attributes=self.case_attributes,
                                                   ml_flagged=self.ml_flagged, n_min=self.n_min)
        return self._profile

    def data_tools(self):
        from smartbpm.pathway.data_tools import DataTools
        return DataTools.from_traces(self.earlier, case_attributes=self.case_attributes, ml_flagged=self.ml_flagged,
                                     n_min=self.n_min)


@st.cache_resource(show_spinner='Loading the verified log and splitting it into the earlier and later period...')
def _real_context(root, stamp):
    from smartbpm.preprocessing import Columns
    from smartbpm.simulation.replay_cohort import PRIMARY, build_cohort, load_verified_events, temporal_cutoff
    events, provenance = load_verified_events(root)
    traces = build_cohort(PRIMARY, events=events, provenance=provenance).traces
    cutoff = pd.Timestamp(temporal_cutoff(root))
    start = pd.to_datetime(traces.start_ts, utc=True)
    earlier = traces.loc[start < cutoff].reset_index(drop=True)
    later = traces.loc[start >= cutoff].reset_index(drop=True)
    amount = pd.to_numeric(events.groupby(Columns().case)['case:Amount'].first(), errors='coerce')
    amount.index = amount.index.astype(str)
    return TwoStageContext(earlier, later, amount.to_frame('amount'), None, str(cutoff.date()))


def get_context(root):
    if 'ts_context' in st.session_state:
        return st.session_state['ts_context']
    source = Path(root) / 'data/processed/domestic_declarations_cleaned.parquet'
    return _real_context(str(root), source.stat().st_mtime_ns)


def get_trail(root, create=False):
    """The decision trail, or None while it does not exist yet (opening the page never creates a file)."""
    path = Path(st.session_state.get('ts_trail_path') or Path(root) / TRAIL_FILE)
    if not create and not path.exists():
        return None
    return DecisionTrail(path)


def get_client(stage='llm_b'):
    """(client, problem) for 'llm_a' or 'llm_b'. Real calls only with the OpenAI provider and a key; each stage has its
    own output budget (pathway.clients). Tests inject 'ts_client'."""
    if 'ts_client' in st.session_state:
        return st.session_state['ts_client'], None
    from smartbpm.pathway.clients import stage_client
    from smartbpm.recommendation_llm import load_config, missing_key_message
    try:
        config = load_config()
    except Exception as error:  # unknown provider name etc.: shown, never raised into the page
        return None, str(error)
    if config.provider != 'openai':
        return None, 'The two-stage workflow uses the OpenAI provider. Set SMARTBPM_LLM_PROVIDER=openai in .env.'
    problem = missing_key_message(config)
    return (None, problem) if problem else (stage_client(config, stage), None)


def _label(activity):
    from smartbpm.ui_recommendations import label
    return label(activity)


def _reviewer():
    return st.session_state.get('ts_reviewer', '')


# --- step 1: evidence and ideas -------------------------------------------------------------------------------------
def _evidence_and_generate(root, trail, client, client_problem):
    from smartbpm.ui_recommendations import finding_text
    st.markdown('### Step 1 · Get ideas from the AI (LLM-A)')
    st.caption('LLM-A sees only verified findings from the data. It gets no list of allowed fixes: it proposes '
               'whatever it thinks would help. Nothing is changed in the business process.')
    if st.button('Load verified evidence', key='ts_load_evidence', help='Recomputes the findings. No AI request.'):
        try:
            from smartbpm.recommendation_evidence import retrieve
            st.session_state['ts_package'] = retrieve(root, include_ml=False)
        except (OSError, ValueError, TypeError, KeyError):
            st.error('Evidence unavailable or inconsistent; no findings were fabricated.')
    package = st.session_state.get('ts_package')
    if not package:
        st.info('Load the verified evidence to start.')
        return
    problems = [e for e in package['evidence'] if e['kind'] in PROBLEM_KINDS]
    names = {e['evidence_id']: finding_text(e)[0] for e in problems}
    chosen = st.multiselect('Findings to send', list(names), default=list(names), format_func=names.get,
                            key='ts_evidence')
    count = st.radio('How many different ideas', [1, 2, 3], index=1, horizontal=True, key='ts_count')
    if client_problem:
        st.warning(client_problem)
    if st.button('Generate ideas (1 AI request)', key='ts_generate', type='primary',
                 disabled=client is None or not chosen):
        from smartbpm.pathway.recommender import generate_recommendations
        from smartbpm.recommendation_evidence import select_evidence
        keep = chosen + [e['evidence_id'] for e in package['evidence'] if e['kind'] in CONTEXT_KINDS]
        with st.spinner('LLM-A is writing ideas...'):
            result = generate_recommendations(client, select_evidence(package, keep), count)
        if not result.ok:
            st.error('No ideas saved: ' + '; '.join(result.errors))
        elif not result.recommendations:
            st.info('LLM-A abstained: ' + result.abstention_reason)
        else:
            trail = trail or get_trail(root, create=True)
            ids = trail.save_recommendations(result.recommendations,
                                             dict(result.provenance, warnings=result.warnings),
                                             package_id=package.get('package_id'))
            st.session_state['ts_selected'] = ids[0]
            st.success(f'{len(ids)} idea(s) saved.')


def _idea_card(record, content):
    st.markdown(f"#### {content.get('title', 'Idea')}")
    st.caption(f"{record['rec_id']} · {STATUS_LABELS.get(record['status'], record['status'])} · "
               f"model {record['provenance'].get('model') or '—'} · prompt {record['provenance'].get('prompt_version')}")
    ui.evidence_badge('ai')
    for name, title in (('problem', 'What the data show'), ('idea', 'The idea'),
                        ('process_change', 'What changes for a declaration'), ('mechanism', 'Why it could help'),
                        ('affected_cases', 'Which declarations'), ('controls_affected', 'Controls affected')):
        if content.get(name):
            st.markdown(f'**{title}.** {content[name]}')
    if content.get('needs_data_not_in_log'):
        st.markdown('**Needs information the log does not have:** ' + '; '.join(content['needs_data_not_in_log']))
    with st.expander('Assumptions, risks and uncertainty'):
        for name in ('assumptions', 'risks', 'uncertainty'):
            for line in content.get(name) or []:
                st.markdown(f'- *{name[:-1] if name.endswith("s") else name}:* {line}')
    for warning in record['provenance'].get('warnings') or []:
        st.warning('Reviewer check: ' + warning)


def _checkpoint_1(trail, record, content, ctx, client):
    rid = record['rec_id']
    st.markdown('**Checkpoint 1 · What should happen with this idea?**')
    left, middle, right = st.columns(3)
    with left:
        if st.button('Plan this idea (LLM-B)', key=f'ts_plan_{rid}', type='primary', disabled=client is None):
            from smartbpm.pathway.compiler import CallBudget, compile_plan
            tools = ctx.data_tools()
            with st.spinner('LLM-B is checking the data and writing a plan...'):
                result = compile_plan(client, content, rid, tools.profile, tools, budget=CallBudget(LLM_B_BUDGET))
            trail.add_compile_result(rid, result)
            st.rerun()
    with middle.popover('Edit the idea text'):
        idea = st.text_area('Idea', value=content.get('idea', ''), key=f'ts_edit_idea_{rid}')
        change = st.text_area('What changes for a declaration', value=content.get('process_change', ''),
                              key=f'ts_edit_change_{rid}')
        if st.button('Save edited text', key=f'ts_edit_save_{rid}'):
            try:
                trail.edit_recommendation(rid, dict(content, idea=idea, process_change=change), _reviewer())
                st.rerun()
            except TrailError as error:
                st.error(str(error))
    with right.popover('Reject the idea'):
        reason = st.text_input('Why', key=f'ts_reject_reason_{rid}')
        if st.button('Reject', key=f'ts_reject_{rid}'):
            try:
                trail.reject_recommendation(rid, reason, _reviewer())
                st.rerun()
            except TrailError as error:
                st.error(str(error))


# --- step 2: plan review ---------------------------------------------------------------------------------------------
def _plan_view(plan_row, ctx):
    plan, report = plan_row['plan'], plan_row['validation']
    st.markdown(f"**Plan version {plan_row['version']}** · made by {plan_row['created_by'].replace('_', ' ')}"
                + (' · ⚠️ created after the evaluation (post-hoc, not counted in the results)'
                   if plan_row['post_hoc'] else ''))
    st.markdown(f"Simulation class: **{CLASS_LABELS.get(report.get('outcome_class'), report.get('outcome_class'))}**")
    st.markdown(selector_text(plan['case_selector'], _label, report.get('selected_cases')))
    for i, step in enumerate(plan['steps'], start=1):
        st.markdown(f'{i}. {plain_step(step, _label)}')
    if not plan['steps']:
        st.caption('No steps: nothing about this idea can be replayed on the recorded steps.')
    rows = assumption_rows(plan)
    if rows:
        st.markdown('**Assumptions (numbers not from the data; each is tested over its range)**')
        st.dataframe(pd.DataFrame(rows), hide_index=True)
    if plan.get('not_simulable_parts'):
        st.markdown('**Not representable with this log:** ' + '; '.join(plan['not_simulable_parts']))
    st.markdown(f"**How faithful the plan is (LLM-B's note):** {plan.get('fidelity_note') or '—'}")
    if plan.get('target_variant'):
        st.markdown('**Target path:** ' + path_text(plan['target_variant'], _label))
    errors, warnings = issue_lines(report)
    for line in errors:
        st.error(line)
    for line in warnings:
        st.warning(line)
    with st.expander(f"What LLM-B checked in the data ({len(plan.get('data_checks') or [])} look-ups)"):
        for check in plan.get('data_checks') or []:
            st.markdown(f"- `{check['tool']}` {json.dumps(check.get('args') or {})[:160]} → {check['finding'][:300]}")
        st.caption(f"Repairs after validator errors: {plan_row['provenance'].get('repairs', 0)} · model calls: "
                   f"{plan_row['provenance'].get('model_calls', '—')}")


def _human_edit_form(trail, plan_row, ctx):
    plan = plan_row['plan']
    key = f"{plan['recommendation_id']}_{plan_row['version']}"
    with st.popover('Edit the plan yourself'):
        share = st.number_input('Share of selected declarations that adopt the change', 0.01, 1.0,
                                float(plan['case_selector']['adoption_share']), 0.05, key=f'ts_he_share_{key}')
        removed, values, sweeps = [], {}, {}
        for i, step in enumerate(plan['steps']):
            st.markdown(f'Step {i + 1}: {plain_step(step, _label)}')
            if not st.checkbox('Keep this step', value=True, key=f'ts_he_keep_{key}_{i}'):
                removed.append(i)
            field_name = MAGNITUDE_FIELDS.get(step['op'])
            current = step.get(field_name) if field_name else (step.get('value_hours')
                                                               if step.get('timing_source') == 'assumed' else None)
            sweep = step.get('sweep_values') if field_name else step.get('sweep_hours')
            if current is not None:
                values[i] = st.number_input('Value', value=float(current), key=f'ts_he_value_{key}_{i}')
                sweeps[i] = st.text_input('Tested values (comma separated)',
                                          ', '.join(f'{v:g}' for v in sweep or []), key=f'ts_he_sweep_{key}_{i}')
        note = st.text_input('Why you changed it', key=f'ts_he_note_{key}')
        if st.button('Save as new version', key=f'ts_he_save_{key}'):
            try:
                parsed = {i: parse_values(text) for i, text in sweeps.items()}
            except ValueError:
                st.error('Tested values must be numbers separated by commas.')
                return
            new = human_edit(plan, adoption_share=share, removed_steps=removed, values=values, sweeps=parsed,
                             note=note)
            report = validate_plan(new, ctx.profile).to_dict()
            try:
                trail.add_plan(new, report, {'stage': 'human_edit', 'reviewer': _reviewer()})
                st.rerun()
            except TrailError as error:
                st.error(str(error))


def _revise_form(trail, plan_row, content, ctx, client):
    plan = plan_row['plan']
    key = f"{plan['recommendation_id']}_{plan_row['version']}"
    with st.popover('Ask LLM-B to revise'):
        instruction = st.text_area('Instruction', key=f'ts_rev_text_{key}',
                                   placeholder='e.g. only apply it to declarations under 200')
        if st.button('Send to LLM-B', key=f'ts_rev_send_{key}', disabled=client is None or not instruction.strip()):
            from smartbpm.pathway.compiler import CallBudget, revise
            tools = ctx.data_tools()
            with st.spinner('LLM-B is revising the plan...'):
                result = revise(client, plan, instruction, content, ctx.profile, tools,
                                budget=CallBudget(LLM_B_BUDGET))
            try:
                trail.add_compile_result(plan['recommendation_id'], result)
                st.rerun()
            except TrailError as error:
                st.error(str(error))


def _show_runs(runs):
    for run in runs:
        result = run['result']
        tag = 'EVALUATION · later period' if run['mode'] == 'evaluation' else 'PREVIEW · earlier period'
        st.markdown(f'**{tag}** · {result_summary(result)}')
        st.dataframe(pd.DataFrame(result_rows(result)), hide_index=True)
        examples = (result.get('points') or [{}])[0].get('examples') or []
        if examples:
            with st.expander('Example declarations before and after'):
                for example in examples:
                    st.markdown(f"`{example['case_id']}`")
                    st.markdown('before: ' + path_text([a for a, _ in example['before']], _label))
                    st.markdown('after: ' + path_text([a for a, _ in example['after']], _label))


def _checkpoint_2(trail, record, content, plan_row, ctx, client, locked):
    rid, version = record['rec_id'], plan_row['version']
    plan, valid = plan_row['plan'], plan_row['validation'].get('valid')
    st.markdown('**Checkpoint 2 · Review the plan before seeing any result**')
    fidelity = plan_row['fidelity']
    if fidelity is None:
        score = st.slider('How faithfully does the plan implement the idea? (1 = not at all, 5 = fully)', 1, 5, 3,
                          key=f'ts_fid_{rid}_{version}')
        comment = st.text_input('Comment (optional)', key=f'ts_fid_comment_{rid}_{version}')
        if st.button('Save fidelity score', key=f'ts_fid_save_{rid}_{version}'):
            try:
                trail.score_fidelity(rid, version, int(score), comment, _reviewer())
                st.rerun()
            except TrailError as error:
                st.error(str(error))
    else:
        st.success(f'Fidelity score: {fidelity} / 5')
    columns = st.columns(4)
    with columns[0]:
        _human_edit_form(trail, plan_row, ctx)
    with columns[1]:
        _revise_form(trail, plan_row, content, ctx, client)
    with columns[2]:
        if st.button('Preview (earlier period)', key=f'ts_preview_{rid}_{version}',
                     disabled=fidelity is None or not valid or not plan['steps']):
            from smartbpm.pathway.executor import PlanInvalid, run_plan
            try:
                with st.spinner('Replaying the earlier period...'):
                    result = run_plan(plan, mode='preview', earlier_traces=ctx.earlier,
                                      case_attributes=ctx.case_attributes, ml_flagged=ctx.ml_flagged,
                                      n_min=ctx.n_min, bootstrap_replications=ctx.preview_replications)
                trail.record_run(rid, version, 'preview', result)
                st.rerun()
            except (PlanInvalid, TrailError) as error:
                st.error(str(error))
    with columns[3]:
        if st.button('Lock this version', key=f'ts_lock_{rid}_{version}',
                     disabled=fidelity is None or not valid or locked is not None or not plan['steps']):
            try:
                trail.lock(rid, version, _reviewer())
                st.rerun()
            except TrailError as error:
                st.error(str(error))
    if fidelity is None:
        st.caption('Preview and lock unlock after you save the fidelity score, so the score is not influenced by '
                   'any result.')


def _checkpoint_3(trail, record, plan_row, ctx, evaluated):
    rid, version = record['rec_id'], plan_row['version']
    st.markdown('### Step 3 · Evaluate the locked plan on the later period and decide')
    if not evaluated:
        st.caption(f'The locked plan runs once on declarations that started on or after {ctx.cutoff or "the cut-off"}'
                   '. It cannot be changed afterwards; later edits are flagged post-hoc.')
        if st.button('Run the evaluation (later period)', key=f'ts_eval_{rid}', type='primary'):
            from smartbpm.pathway.executor import PlanInvalid, run_plan
            try:
                with st.spinner('Replaying the later period...'):
                    result = run_plan(plan_row['plan'], mode='evaluation', earlier_traces=ctx.earlier,
                                      later_traces=ctx.later, locked=True, case_attributes=ctx.case_attributes,
                                      ml_flagged=ctx.ml_flagged, n_min=ctx.n_min,
                                      bootstrap_replications=ctx.evaluation_replications)
                trail.record_run(rid, version, 'evaluation', result)
                st.rerun()
            except (PlanInvalid, TrailError) as error:
                st.error(str(error))
        return
    st.markdown('**Checkpoint 3 · Your decision**')
    decision = st.radio('Decision', list(DECISION_LABELS), format_func=DECISION_LABELS.get, horizontal=True,
                        key=f'ts_dec_{rid}')
    notes = st.text_area('Reason (required, except for “Modify the plan”)', key=f'ts_dec_notes_{rid}')
    if st.button('Record decision', key=f'ts_dec_save_{rid}'):
        try:
            trail.decide(rid, version, decision, notes, _reviewer())
            st.rerun()
        except TrailError as error:
            st.error(str(error))


def _trail_view(full):
    with st.expander('Decision trail (everything recorded for this idea)'):
        rows = [{'When': e['created_at'][:19].replace('T', ' '), 'Version': e['version'] or '—',
                 'What': e['kind'].replace('_', ' '), 'Details': json.dumps(e['payload'], ensure_ascii=False)[:200],
                 'Who': e['reviewer'] or '—'} for e in full['events']]
        rows += [{'When': p['created_at'][:19].replace('T', ' '), 'Version': p['version'],
                  'What': f"plan version ({p['created_by'].replace('_', ' ')})" + (' · post-hoc' if p['post_hoc'] else ''),
                  'Details': CLASS_LABELS.get(p['validation'].get('outcome_class'), ''), 'Who': '—'}
                 for p in full['plans']]
        rows += [{'When': r['created_at'][:19].replace('T', ' '), 'Version': p['version'], 'What': r['mode'] + ' run',
                  'Details': result_summary(r['result']), 'Who': '—'} for p in full['plans'] for r in p['runs']]
        st.dataframe(pd.DataFrame(sorted(rows, key=lambda r: r['When'])), hide_index=True)


# --- page -----------------------------------------------------------------------------------------------------------
def render_two_stage(root):
    ui.page_header('What could improve the process, and would it really help?',
                   'Two-stage AI: LLM-A proposes ideas freely · LLM-B turns one idea into a concrete plan · the plan '
                   'is replayed on real declarations · you decide.')
    st.info('The AI only proposes. You score, edit, lock and decide; every step is recorded and cannot be changed '
            'afterwards. No business process is changed here.')
    st.text_input('Your name (recorded with your decisions)', key='ts_reviewer')
    try:
        trail = get_trail(root)
    except (OSError, ValueError) as error:
        st.error(f'Decision trail storage unavailable: {error}')
        return
    client_a, client_problem = get_client('llm_a')
    client, _ = get_client('llm_b')
    with st.container(border=True):
        _evidence_and_generate(root, trail, client_a, client_problem)
    try:
        trail = get_trail(root)
    except (OSError, ValueError) as error:
        st.error(f'Decision trail storage unavailable: {error}')
        return
    records = trail.recommendations() if trail is not None else []
    if not records:
        return
    ids = [r['rec_id'] for r in records]
    titles = {r['rec_id']: f"{r['content'].get('title', r['rec_id'])} · {STATUS_LABELS.get(r['status'], r['status'])}"
              for r in records}
    if st.session_state.get('ts_selected') not in ids:
        st.session_state['ts_selected'] = ids[0]
    rid = st.selectbox('Idea', ids, format_func=titles.get, key='ts_selected')
    record = next(r for r in records if r['rec_id'] == rid)
    full = trail.trail(rid)
    content = full['current_content']
    with st.container(border=True):
        _idea_card(record, content)
        if record['status'] in ('new', 'compile_failed'):
            if record['status'] == 'compile_failed':
                failure = [e for e in full['events'] if e['kind'] == 'compile_failed'][-1]['payload']
                st.error('LLM-B could not produce a plan: ' + '; '.join(failure.get('errors') or []))
                st.caption('The attempt is recorded in the decision trail. You can click “Plan this idea” again.')
            try:
                ctx = get_context(root)
            except (OSError, ValueError, KeyError) as error:
                st.error(f'The verified log could not be loaded: {error}')
                return
            _checkpoint_1(trail, record, content, ctx, client)
            return
        if record['status'] == 'rejected' and not full['plans']:
            st.warning('This idea was rejected.')
            _trail_view(full)
            return
    try:
        ctx = get_context(root)
    except (OSError, ValueError, KeyError) as error:
        st.error(f'The verified log could not be loaded: {error}')
        return
    plans = full['plans']
    locked = full['locked_version']
    with st.container(border=True):
        st.markdown('### Step 2 · Review the plan (LLM-B)')
        versions = [p['version'] for p in plans]
        default = versions.index(locked) if locked in versions else len(versions) - 1
        version = st.selectbox('Plan version', versions, index=default, key=f'ts_version_{rid}',
                               format_func=lambda v: f'version {v}' + (' (locked)' if v == locked else ''))
        plan_row = next(p for p in plans if p['version'] == version)
        _plan_view(plan_row, ctx)
        if record['status'] in ('plan_review', 'locked', 'evaluated'):
            _checkpoint_2(trail, record, content, plan_row, ctx, client, locked)
        _show_runs([r for r in plan_row['runs'] if r['mode'] == 'preview'])
    if locked is not None:
        locked_row = next(p for p in plans if p['version'] == locked)
        evaluated = any(r['mode'] == 'evaluation' for r in locked_row['runs'])
        with st.container(border=True):
            _show_runs([r for r in locked_row['runs'] if r['mode'] == 'evaluation'])
            if record['status'] in ('locked', 'evaluated'):
                _checkpoint_3(trail, record, locked_row, ctx, evaluated)
            else:
                decisions = [e for e in full['events'] if e['kind'] == 'decision']
                if decisions:
                    last = decisions[-1]['payload']
                    st.success(f"Decision: {DECISION_LABELS.get(last['decision'])} — {last['notes']}")
    _trail_view(full)
