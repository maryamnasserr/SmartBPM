"""Decision trail: the six linked steps behind one what-if result, read from ``report['research_trace']``.

READ ONLY. Nothing here builds, edits or re-signs a trace; it only reads the trace that
``research_traceability.build_traceability`` attached to the scenario report and checks that its
links still connect. A link that cannot be confirmed is shown as **missing** in red, never hidden.

``trail_steps`` is pure (testable without a running app); ``render_decision_trail`` draws it.
"""
import streamlit as st

from smartbpm import ui_components as ui
from smartbpm.research_traceability import ML_KINDS, validate_research_trace
from smartbpm.simulation.common import digest

TRAIL_TITLE = 'Decision trail'
# (key, evidence badge kind, step title) in timeline order.
STEPS = (
    ('finding', 'fact', 'Finding from data'),
    ('prediction', 'prediction', 'Prediction & explanation'),
    ('rule', 'documentation', 'Official rule retrieved'),
    ('suggestion', 'ai', 'AI suggestion'),
    ('decision', 'decision', 'Human decision'),
    ('whatif', 'whatif', 'What-if result'),
)
OK, MISSING, NOT_USED, NONE_RETRIEVED = 'ok', 'missing', 'not used', 'none retrieved'


def _finding_title(item):
    from smartbpm.ui_recommendations import finding_text  # lazy: keeps this module light to import
    try:
        return finding_text(item)[0]
    except (KeyError, TypeError, ValueError):
        return item.get('kind', 'finding').replace('_', ' ')


def _days(value):
    return f'{value * 24:,.1f} hours' if abs(value) < 1 else f'{value:,.1f} days'


def _step(key, status, sentence, details, problems=()):
    return {'key': key, 'status': status, 'sentence': sentence, 'details': details, 'problems': list(problems)}


def _finding(trace):
    analysis = trace.get('analysis') or {}
    findings = [f for f in analysis.get('cited_findings') or [] if f.get('kind') not in ML_KINDS]
    details = {'evidence_package_id': analysis.get('evidence_package_id'),
               'analysis_version': analysis.get('version'), 'scope': analysis.get('scope'),
               'dataset_sha256': (trace.get('dataset') or {}).get('dataset_sha256'),
               'findings': [{'evidence_id': f.get('evidence_id'), 'kind': f.get('kind'),
                             'source_sha256': f.get('source_sha256')} for f in findings]}
    problems = []
    if not findings:
        problems.append('No verified data finding is recorded for this recommendation.')
    if not details['evidence_package_id']:
        problems.append('Evidence package ID is not recorded.')
    if problems:
        return _step('finding', MISSING, problems[0], details, problems)
    names = '; '.join(_finding_title(f) for f in findings)
    return _step('finding', OK, f'The data showed: {names}.', details)


def _prediction(trace):
    ml = trace.get('ML_relationship')
    if not isinstance(ml, dict):
        return _step('prediction', MISSING, 'The record of whether model predictions were used is missing.', {},
                     ['ML_relationship is absent from the trace.'])
    cited = ml.get('cited_evidence_ids') or []
    findings = {f.get('evidence_id'): f for f in (trace.get('analysis') or {}).get('cited_findings') or []}
    details = {'supplied_evidence_ids': ml.get('supplied_evidence_ids') or [], 'cited_evidence_ids': cited,
               'causal_parameter_link': ml.get('causal_parameter_link')}
    if not cited:
        offered = 'were available but ' if details['supplied_evidence_ids'] else ''
        return _step('prediction', NOT_USED, f'Model predictions {offered}were not used for this suggestion.', details)
    unknown = [eid for eid in cited if eid not in findings]
    if unknown:
        return _step('prediction', MISSING, 'A cited prediction cannot be found among the recorded findings.', details,
                     [f'Unresolved evidence ID: {eid}' for eid in unknown])
    names = '; '.join(_finding_title(findings[eid]) for eid in cited)
    return _step('prediction', OK, f'The suggestion also used {names}. This shows a link, not a cause.', details)


def _rule(trace):
    rag = trace.get('rag')
    citations = ((trace.get('recommendation') or {}).get('content') or {}).get('source_citations') or []
    cited = [f"{c.get('source_id')}/{c.get('passage_id')}" for c in citations]
    if rag is None:
        details = {'rag_context': None, 'cited_passages': cited}
        if cited:  # citations without a saved snapshot are a broken link, not "none"
            return _step('rule', MISSING, 'Official passages are cited but the retrieved snapshot is missing.',
                         details, ['Citations exist without a saved RAG context.'])
        return _step('rule', NONE_RETRIEVED, 'None retrieved: official documents were switched off for this suggestion.',
                     details)
    passages = rag.get('passages') or []
    retrieved = [f"{p.get('source_id')}/{p.get('passage_id')}" for p in passages]
    details = {'knowledge_version': rag.get('knowledge_version'), 'context_id': rag.get('context_id'),
               'evidence_package_id': rag.get('evidence_package_id'),
               'retrieved_passages': retrieved, 'cited_passages': cited}
    problems = [f'Cited passage {ref} was not among the retrieved passages.' for ref in cited if ref not in retrieved]
    package = (trace.get('analysis') or {}).get('evidence_package_id')
    if rag.get('evidence_package_id') != package:
        problems.append('Retrieved documents belong to a different evidence package than the finding.')
    if problems:
        return _step('rule', MISSING, problems[0], details, problems)
    if not passages:
        return _step('rule', NONE_RETRIEVED, 'None retrieved: no approved official passage matched this finding.', details)
    titles = {f"{p.get('source_id')}/{p.get('passage_id')}": p.get('title') or p.get('passage_id') for p in passages}
    texts = {f"{p.get('source_id')}/{p.get('passage_id')}": (p.get('text') or '').strip() for p in passages}
    if cited:
        # Name the rule and say what it states (one short sentence each), from the saved snapshot.
        stated = ' '.join(f'“{titles[r]}”: {texts[r]}' if texts[r] else f'“{titles[r]}”.' for r in cited)
        return _step('rule', OK, 'The suggestion cites the official rule ' + stated, details)
    return _step('rule', OK, f'{len(passages)} official passage(s) were retrieved; the suggestion cites none of them.',
                 details)


def _suggestion(trace):
    rec = trace.get('recommendation') or {}
    content = rec.get('content') or {}
    details = {k: rec.get(k) for k in ('id', 'generation_id', 'generation_content_hash', 'provider', 'model',
                                       'prompt_sha256')}
    problems = [f'{name} is not recorded.' for name in ('id', 'generation_id', 'generation_content_hash')
                if not details[name]]
    if details['id'] and details['generation_id'] and not str(details['id']).startswith(details['generation_id']):
        problems.append('Recommendation ID does not belong to the recorded generation.')
    if not content.get('title'):
        problems.append('Suggestion text is not recorded.')
    if problems:
        return _step('suggestion', MISSING, problems[0], details, problems)
    by = ' · '.join(x for x in (details['provider'], details['model']) if x)
    return _step('suggestion', OK, f"The AI{' (' + by + ')' if by else ''} suggested: {content['title']}.", details)


def _decision(trace):
    approval = trace.get('approval') or {}
    history = approval.get('history') or []
    latest = history[-1] if history else {}
    notes = (approval.get('notes') or '').strip()
    date = (latest.get('created_at') or '')[:10]
    reviewer = (latest.get('reviewer') or '').strip()
    details = {'status': approval.get('status'), 'reviewer': reviewer or None, 'date': date or None,
               'notes': notes or None, 'review_history': history}
    problems = []
    if approval.get('status') != 'approved' or latest.get('status') != 'approved':
        problems.append('No approval is recorded for this recommendation.')
    if not notes:
        problems.append('Reviewer notes are missing.')
    if not date:
        problems.append('Decision date is missing.')
    if not reviewer:
        problems.append('Reviewer name is missing.')
    if problems:
        return _step('decision', MISSING, problems[0], details, problems)
    return _step('decision', OK, f'Approved by {reviewer} on {date}. Reviewer notes: “{notes}”', details)


def _whatif(trace, report):
    sim = trace.get('simulation') or {}
    details = {k: sim.get(k) for k in ('engine', 'model_id', 'scenario_name', 'relative_change', 'seeds',
                                       'comparison_sha256', 'baseline_validation_sha256')}
    comparison = report.get('comparison')
    problems = []
    if not sim:
        problems.append('No what-if run is recorded in the trace.')
    elif comparison is None or sim.get('comparison_sha256') != digest(comparison):
        problems.append('The displayed results do not match the recorded what-if run.')
    mean = next((r for r in comparison or [] if r.get('metric') == 'mean_days'), None)
    if not problems and mean is None:
        problems.append('Average time to finish is not in the what-if results.')
    if problems:
        return _step('whatif', MISSING, problems[0], details, problems)
    runs = len(sim.get('seeds') or [])
    return _step('whatif', OK, f"With the “{sim.get('scenario_name')}” change ({sim.get('relative_change', 0):+.0%}), "
                 f"the average declaration took {_days(mean['baseline'])} → {_days(mean['scenario'])} "
                 f'across {runs} simulated runs (a what-if, not a forecast).', details)


def trace_integrity(report):
    """(ok, message): whether the trace still matches its own ID and the displayed report."""
    try:
        validate_research_trace(report)
        return True, 'Trace verified: ID ' + report['research_trace']['trace_id']
    except (ValueError, KeyError, TypeError) as exc:
        return False, f'Trace verification failed: {exc}'


def trail_steps(report):
    """Six steps in order; each has key, status, sentence, details, problems. Never drops a step."""
    trace = (report or {}).get('research_trace')
    if not isinstance(trace, dict):
        return [_step(key, MISSING, 'No research trace is recorded for this result.', {},
                      ['research_trace is absent.']) for key, _, _ in STEPS]
    builders = {'finding': _finding, 'prediction': _prediction, 'rule': _rule, 'suggestion': _suggestion,
                'decision': _decision, 'whatif': lambda t: _whatif(t, report)}
    steps = []
    for key, _, _ in STEPS:
        try:
            steps.append(builders[key](trace))
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            steps.append(_step(key, MISSING, 'This link could not be read from the trace.', {}, [repr(exc)]))
    return steps


def _status_line(status):
    if status == MISSING:
        st.badge('Missing', icon='⛔', color='red')
    elif status in (NOT_USED, NONE_RETRIEVED):
        st.badge(status.capitalize(), color='gray')
    else:
        st.badge('Linked', icon='🔗', color='green')


def render_decision_trail(report):
    st.markdown('### ' + TRAIL_TITLE)
    st.caption('How this what-if result connects back to the data, the AI suggestion and the human decision. '
               'Read from the saved research trace; nothing is recalculated here.')
    if report is None:
        st.info('Run the what-if above to see its decision trail. Each run records its own trace.')
        return
    ok, message = trace_integrity(report)
    (st.caption if ok else st.error)(message)
    titles = {key: (kind, title) for key, kind, title in STEPS}
    steps = trail_steps(report)
    for number, step in enumerate(steps, 1):
        kind, title = titles[step['key']]
        with st.container(border=True):
            st.markdown(f'**{number} · {title}**')
            ui.evidence_badge(kind)
            _status_line(step['status'])
            sentence = step['sentence']
            st.markdown(f':red[**Missing:** {sentence}]' if step['status'] == MISSING else sentence)
            for problem in step['problems'][1:]:
                st.markdown(f':red[- {problem}]')
            with st.expander('IDs and hashes (analysts)'):
                st.json(step['details'], expanded=True)
        if number < len(steps):
            st.caption('↓')
