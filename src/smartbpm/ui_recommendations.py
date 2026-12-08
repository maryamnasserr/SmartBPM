"""AI Recommendations page as a four-step guide; all model/repository logic is separate.

1. Pick a problem        – verified findings as plain cards (📊)
2. See the evidence      – the selected finding's numbers (📊) next to retrieved official passages (📘)
3. Get an AI suggestion  – explicit Generate button; the validated result as a candidate card (🤖)
4. Decide                – the human approve/reject form; the stored decision (✅)

Safeguards (unchanged): generation happens only on the Generate click (one request, no automatic retry);
identical inputs reuse the saved result; only validated output is stored or shown; approval needs a reviewer
name, notes and the confirmation checkbox; archived MOCK fixtures stay hidden unless explicitly shown.
Technical details (provider, hashes, prompt version, raw JSON, validation, exports) live in the analyst section.

Pure text helpers (``finding_text``, ``format_hours``, ``simulation_check``, ``decision_text``,
``intervention_text``) are testable without a running app.
"""
import os
from pathlib import Path
import sqlite3

import streamlit as st

from smartbpm import ui_components as ui
from smartbpm.recommendation_evidence import canonical, retrieve, select_evidence
from smartbpm.recommendation_llm import LLMClient, LLMConfig, PROMPT_VERSION, ProviderError, key_status, load_config
from smartbpm.recommendation_service import generate_recommendations
from smartbpm.recommendation_validation import RecommendationError
from smartbpm.recommendation_repository import RecommendationRepository
from smartbpm.rag_knowledge import KnowledgeError, load_knowledge
from smartbpm.rag_retrieval import retrieve_context
from smartbpm.rag_validation import retrieval_citation_summary


def repository_for(root):
    return RecommendationRepository(Path(os.environ.get('SMARTBPM_RECOMMENDATION_DB',
        str(Path(root)/'outputs/recommendations/recommendations.sqlite3'))))


def go_to_scenarios():
    st.session_state['navigation'] = 'Simulation & Comparison'
    st.session_state['section_Simulation & Comparison'] = 'Current vs AI-recommended'


NO_KEY_TEXT = ('Live generation is off: no Groq API key found. Add it to %USERPROFILE%\\.streamlit\\secrets.toml '
               '(see USER_GUIDE) and restart the app.')
OPENAI_NO_KEY_TEXT = ('Live generation is off: no OpenAI API key found. Set OPENAI_API_KEY in .env (copy .env.example) '
                      'and restart the app.')
PROVIDER_LABELS = {'openai': 'OpenAI', 'groq': 'Groq', 'mock': 'Mock'}


def active_config():
    """(config, error message or None) for the provider selected in the environment; never raises."""
    try:
        return load_config(), None
    except ProviderError as exc:
        return LLMConfig(), str(exc)


def provider_label(config):
    return PROVIDER_LABELS.get(config.provider, 'Groq' if config.provider == 'unconfigured' else config.provider)


def no_key_text(config):
    return OPENAI_NO_KEY_TEXT if config.provider == 'openai' else NO_KEY_TEXT
ICONS = {'done': '✅', 'ready': '✅', 'to do': '⬜', 'blocked': '⛔', 'off': '➖', 'on': '✅'}
CANDIDATE_TEXT = 'This is a candidate, not a decision.'
PASSAGES_SENT = 'These passages will be sent to the AI'
PASSAGES_NOT_SENT = 'Shown for context only; not sent to the AI (RAG is off)'
PROBLEM_KINDS = ('repetition', 'observed_gap')
LEGACY_LABEL = 'Legacy approval – re-review required'
LEGACY_SIMULATION_TEXT = 'Not yet: this approval has no named reviewer. Re-review it in Step 4 first.'


def request_size(chosen, rag):
    """(estimated input tokens, limit): the same conservative check LLMClient.generate applies before sending."""
    import math
    from smartbpm.recommendation_llm import messages_for
    config = active_config()[0]   # OpenAI and Groq use the same local context budget
    estimate = math.ceil(len(canonical(messages_for(chosen, 1, rag=rag)).encode('utf-8')) / 3)
    return estimate, config.context_tokens - config.max_tokens - 256


def anchor(recommendation_id):
    return 'review-' + ''.join(c for c in recommendation_id if c.isalnum() or c == '-')


# --- pure text helpers -----------------------------------------------------------------------------------------

def status_text(word, detail=''):
    """Step status line, e.g. '✅ done: 13 verified findings'."""
    return f'{ICONS[word]} {word}' + (f': {detail}' if detail else '')


def label(activity):
    """Business label for a recorded activity; the raw name when no label exists (e.g. synthetic fixtures)."""
    from smartbpm.business_view import activity_label
    try:
        return activity_label(activity)
    except ValueError:
        return activity


def format_hours(hours):
    hours = float(hours)
    if hours >= 48:
        return f'{hours / 24:.1f} days'
    if hours >= 1:
        return f'{hours:.1f} hours'
    return f'{hours * 60:.0f} minutes'


def finding_text(item):
    """(title, one-line description, key-number label, key-number value) for one verified finding."""
    facts, kind = item['facts'], item['kind']
    if kind == 'repetition':
        cases, cohort = facts['cases'], facts.get('cohort_cases') or 0
        share = f'{cases / cohort:.0%}' if cohort else f'{cases:,}'
        return (f"“{label(facts['activity'])}” happens more than once",
                f"In {cases:,} of {cohort:,} declarations this step was repeated "
                f"({facts['excess_occurrences']:,} extra times in total).",
                'Declarations affected' if not cohort else 'Share of declarations', share)
    if kind == 'observed_gap':
        return (f"Waiting between “{label(facts['source'])}” and “{label(facts['target'])}”",
                f"Seen in {facts['case_count']:,} declarations. Elapsed time between the two recorded steps "
                '(includes waiting; not work time).',
                'Typical wait (median)', format_hours(facts['median_hours']))
    if kind == 'historical_summary':
        return ('Overall picture', f"{facts['total_cases']:,} declarations with {facts['total_events']:,} recorded steps.",
                'Declarations', f"{facts['total_cases']:,}")
    if kind == 'variant':
        return ('A common path through the process',
                f"{len(facts.get('sequence', []))} steps from first to last recorded activity.", None, None)
    return ({'predictive_association': 'Early-warning model results (checked on past data)',
             'global_xai': 'Factors the early-warning model relies on',
             'local_xai': 'Explanation for one past declaration'}.get(kind, kind.replace('_', ' ').capitalize()),
            'Context for the AI; details are in the analyst section.', None, None)


def intervention_text(rec):
    """Type, transition (source → target) or repeated activity, and scenario sizes in plain words."""
    sizes = ', '.join(f"{s['name']} {s['relative_change']:+.0%}" for s in rec['proposed_scenarios'])
    if rec['intervention_type'] == 'observed_gap_scale_adjustment':
        return f"shorten the recorded gap on {' → '.join(rec['affected_activities'])} ({sizes})"
    return f"reduce repetition of {rec['target_activity']} ({sizes})"


def simulation_check(record):
    """(testable, reason): can this proposal run in Scenario Comparison once approved?"""
    from smartbpm import interventions_catalog as catalogue
    rec = record['content']
    if record['generation']['metadata']['mock']:
        return False, 'this is an archived MOCK test fixture, not an AI suggestion; fixtures never reach the simulation.'
    if rec['intervention_type'] not in catalogue.CATALOGUE:
        return False, 'the simulation has no engine for this kind of change.'
    item = catalogue.entry(rec['intervention_type'])
    binding = [e for e in record['evidence_provenance'] if e['kind'] == item['evidence_kind']
               and e['facts'].get(item['evidence_target_field']) == rec['target_activity']]
    problem = 'it does not point at exactly one supporting finding' if len(binding) != 1 \
        else catalogue.binding_problem(rec['intervention_type'], binding[0])
    if problem:
        return False, problem[0].lower() + problem[1:] if problem[0].isupper() else problem
    what = ('replays past declarations with fewer repeats of this step'
            if item['evidence_kind'] == 'repetition' else 'replays past declarations with shorter waits on this handover')
    return True, f'after approval, Simulation & Comparison {what}. It is a what-if on past data, not a forecast.'


def simulation_answer(record):
    """The card's answer line: Yes/No with the reason, or 'Not yet' for a legacy approval without a reviewer."""
    testable, reason = simulation_check(record)
    if testable and record.get('legacy_approval'):
        return LEGACY_SIMULATION_TEXT  # the engine could run it, but the approval cannot be used until re-reviewed
    return ('**Yes** — ' if testable else '**No** — ') + reason


def decision_text(record):
    """'Approved by X on YYYY-MM-DD' for the latest stored review, or None while pending."""
    if record['review_status'] == 'pending' or not record['review_history']:
        return None
    latest = record['review_history'][-1]
    who = (latest.get('reviewer') or '').strip() or 'an unnamed reviewer'
    return f"{record['review_status'].title()} by {who} on {latest['created_at'][:10]}"


# --- rendering helpers ------------------------------------------------------------------------------------------

def step_header(number, title, status):
    st.markdown(f'### Step {number} · {title}')
    st.caption('Status · ' + status)


def finding_card(item, picked=False, key=None):
    title, description, number_label, number = finding_text(item)
    with st.container(border=True):
        ui.evidence_badge('fact')
        st.markdown(f'**{title}**')
        st.write(description)
        if number is not None:
            st.metric(number_label, number)
        if key is not None:
            if picked:
                st.success('Selected problem', icon=':material/check:')
            else:
                st.button('Pick this problem', key=key, on_click=st.session_state.__setitem__,
                          args=('rec_problem', item['evidence_id']))


def finding_numbers(item):
    """The selected finding's numbers as metrics (📊)."""
    facts = item['facts']
    if item['kind'] == 'repetition':
        cohort = facts.get('cohort_cases') or 0
        rows = [('Declarations with a repeat', f"{facts['cases']:,}"),
                ('Extra repetitions', f"{facts['excess_occurrences']:,}")]
        if cohort:
            rows.append(('Share of all declarations', f"{facts['cases'] / cohort:.0%}"))
    elif item['kind'] == 'observed_gap':
        rows = [('Declarations with this handover', f"{facts['case_count']:,}"),
                ('Typical wait (median)', format_hours(facts['median_hours']))]
        if facts.get('p95_hours') is not None:
            rows.append(('Long waits (1 in 20 is longer)', format_hours(facts['p95_hours'])))
        if facts.get('frequency') is not None:
            rows.append(('Times it happened', f"{facts['frequency']:,}"))
    else:
        rows = []
    for column, (name, value) in zip(st.columns(max(len(rows), 1)), rows):
        column.metric(name, value)
    st.caption('Historical association only; it does not show the cause or a guaranteed improvement.')


def source_name(context, passage):
    source = context.get('sources', {}).get(passage['source_id'], {})
    return source.get('title', passage['source_id'])


def show_passages(context, citations=None):
    """Official passages (📘) with their source names; when `citations` is given, only the cited ones."""
    cited = {(c['source_id'], c['passage_id']) for c in citations} if citations is not None else None
    for passage in context['passages']:
        if cited is not None and (passage['source_id'], passage['passage_id']) not in cited:
            continue
        with st.container(border=True):
            st.markdown(f"**{passage['title']}** · {passage['passage_id']}")
            st.caption('Source: ' + source_name(context, passage))
            st.write(passage['text'])
            st.markdown('[Open source](' + passage['source_url'] + ') · ' + passage['locator'])
            st.caption('Limitations: ' + passage['limitations'])


def proposal_card(record):
    """The validated AI proposal as a candidate card (🤖); never an unvalidated output."""
    rec = record['content']
    with st.container(border=True):
        ui.evidence_badge('ai')
        st.markdown(f"#### {rec['title']}")
        st.warning(CANDIDATE_TEXT + ' A person must review it in step 4 before anything else happens.', icon='🤖')
        st.markdown('**Problem**')
        bound = [e for e in record['evidence_provenance'] if e['kind'] in PROBLEM_KINDS]
        st.write(finding_text(bound[0])[0] if bound else rec['title'])
        st.markdown('**📊 Why we think so**')
        for evidence in record['evidence_provenance']:
            title, description, number_label, number = finding_text(evidence)
            st.markdown(f'- **{title}.** {description}' + (f' {number_label}: **{number}**.' if number else ''))
        st.markdown('**📘 What the official rules say**')
        saved_context = record['generation']['metadata'].get('rag')
        if saved_context is not None:
            summary = retrieval_citation_summary(saved_context, rec.get('source_citations', []))
            show_passages(saved_context, rec.get('source_citations', []))
            st.caption(f"Retrieved {len(summary['retrieved'])}: {', '.join(summary['retrieved']) or 'none'} · "
                       f"Cited {len(summary['cited'])}: {', '.join(summary['cited']) or 'none'}")
            st.caption('The citation is checked automatically; whether the passage really supports the idea needs '
                       'your judgement.')
        else:
            st.caption('Not checked against official documents (they were switched off for this suggestion).')
        cited_rule = saved_context is not None and any(
            c.get('passage_id') == ui.RESUBMISSION_RULE_ID for c in rec.get('source_citations', []))
        if any(e['kind'] == 'repetition' for e in bound) and not cited_rule:
            ui.resubmission_rule()
        st.markdown('**Suggested change**')
        st.write(rec['suggested_change'])
        st.markdown('**Expected effect**')
        st.write(rec['expected_mechanism'])
        st.caption(rec['expected_direction'] + '. Sizes to try in the simulation: ' + ', '.join(
            f"{s['name']} {s['relative_change']:+.0%}" for s in rec['proposed_scenarios']) + ' (hypothetical, not measured).')
        st.markdown('**Assumptions & risks**')
        for heading, field in (('Assumption', 'assumptions'), ('Risk', 'risks'), ('Uncertainty', 'uncertainty')):
            for line in rec[field]:
                st.markdown(f'- *{heading}:* {line}')
        st.markdown('**Can it be tested in the simulation?**')
        st.markdown(simulation_answer(record))
        st.caption('In simulation terms: ' + intervention_text(rec))
        st.markdown(executable_text(rec))
        evidence_and_simulation_details(record)


def shows_rule(context):
    """True when the official resubmission passage is among the passages shown for this context."""
    return context is not None and any(p.get('passage_id') == ui.RESUBMISSION_RULE_ID
                                       for p in context.get('passages') or [])


def executable_text(rec):
    """'Executable as: <catalogue mechanism> No causal duration benefit is estimated.' (main view)."""
    from smartbpm import interventions_catalog as catalogue
    try:
        mechanism = catalogue.entry(rec['intervention_type'])['mechanism']
    except (ValueError, KeyError):
        mechanism = 'not in the executable catalogue, so it cannot be run in the simulation.'
    return '**Executable as:** ' + mechanism + ' **No causal duration benefit is estimated.**'


def evidence_and_simulation_details(record):
    """Per-suggestion analyst details: cited evidence, intervention JSON, scenario sizes and source captions."""
    rec = record['content']
    with st.expander('Evidence and simulation details', expanded=False):
        st.caption(record['recommendation_id'] + ' · prompt '
                   + str(record['generation']['metadata'].get('prompt_version', 'unknown')))
        st.caption('Abstention review flag: not applicable (this is a proposal, not an abstention).')
        st.markdown('**Cited evidence — exact retrieved findings**')
        for evidence in record['evidence_provenance']:
            with st.container(border=True):
                show_evidence(evidence)
        st.markdown('**Documented context**')
        saved_context = record['generation']['metadata'].get('rag')
        if saved_context is not None:
            st.caption('Knowledge version: ' + saved_context['knowledge_version'][:16])
            cited = {(c['source_id'], c['passage_id']) for c in rec.get('source_citations', [])}
            for passage in saved_context['passages']:
                if (passage['source_id'], passage['passage_id']) not in cited:
                    continue
                st.markdown(f"{passage['title']} · {passage['source_id']} / {passage['passage_id']}")
                st.caption('Documented context · ' + passage['authority'] + ' · scope: ' + passage['scope'])
                st.caption('Location: ' + passage['locator'])
            st.caption('These are the sources saved with this generation. Citation identity is checked; factual '
                       'entailment and applicability need human review.')
        else:
            st.caption('Generated without document retrieval. No external source citations were supplied.')
        st.markdown('**Proposed simulation input — not an evaluated benefit**')
        st.json({'intervention': rec['intervention_type'], 'parameter': rec['parameter'],
                 'target': rec['target_activity'], 'affected_activities': rec['affected_activities']})
        st.markdown('**Scenario sizes**')
        st.dataframe(rec['proposed_scenarios'], hide_index=True, width='stretch')


def stored_decision(record):
    """The stored human decision (✅) with reviewer, date and notes."""
    text = decision_text(record)
    if text is None:
        st.caption('No decision yet: pending review.')
        return
    with st.container(border=True):
        ui.evidence_badge('decision')
        st.markdown('**' + text + '**')
        st.write('Reviewer notes: ' + (record['review_notes'] or '(none)'))


def show_evidence(item):
    st.caption(item['evidence_id'] + ' · ' + item['kind'])
    st.write(item['facts'])
    st.caption('Method: ' + item['method'])
    st.caption('Source: ' + item['source'] + ' · analysis ' + item['analysis_version'] + ' · SHA-256 ' + item['source_sha256'])
    st.caption('Limitations: ' + ' '.join(item['limitations']))


def visible(records, show_fixtures):
    return [r for r in records if show_fixtures or not r['generation']['metadata']['mock']]


# --- page ---------------------------------------------------------------------------------------------------------

def render_recommendations(root, activities):
    ui.page_header('Which process problem should we try to fix, and how?',
                   'SmartBPM AI Process Improvement Analyst · four steps: pick a problem, see the evidence, '
                   'get an AI suggestion, decide.')
    st.info('The AI only suggests. A person decides in step 4, and approved ideas can then be tried as a what-if in '
            'Simulation & Comparison. No business process is changed here.')
    ui.scope_note('its own whole-declaration scope, set in ⚙️ Settings (the full event log by default, or the '
                  'declarations containing one chosen activity)')
    config, config_error = active_config()
    client = LLMClient(config)
    has_key = client.configured
    name = provider_label(config)
    if config_error:
        st.error(config_error)

    # Settings come first because every step depends on them. Nothing here sends a request.
    with st.expander('⚙️ Settings', expanded=False):
        st.caption(key_status())  # where the key came from; never the key itself
        st.caption(f'Provider: {name} · {config.model or "not configured"}. One request per click, no automatic retries. Saved '
                   'results are reused for unchanged inputs. Only selected aggregate findings leave the backend.')
        rag_enabled = st.checkbox('Ground recommendations with documented process knowledge (RAG)',
            value=False, key='rec_rag_enabled', help='Local retrieval makes no API request. Review sources before explicitly generating.')
        scope = st.selectbox('Process analysis scope', ['Full event log', 'Cases containing activity'],
                             help='This page uses its own whole-case scope; sidebar filters do not apply.')
        activity = st.selectbox('Scope activity', activities) if scope != 'Full event log' else None
        include_ml = st.checkbox('Include verified global ML and XAI evidence', value=True)
        local_case = st.checkbox('Include explanation for first historical validation case', value=False, disabled=not include_ml)
        show_fixtures = st.checkbox('Show archived MOCK test fixtures', value=False,
            help='Archived workflow fixtures are not AI recommendations or evidence of model quality.')
    # The reviewed knowledge is always loaded: local retrieval makes no API request, so step 2 always shows the
    # matching official passages. The RAG setting only decides whether they are sent to the AI.
    knowledge, knowledge_error, rag_error = None, None, None
    try:
        knowledge = load_knowledge(Path(root)/'data/rag_knowledge')
        if not knowledge['ready']:
            raise KnowledgeError('No approved domestic knowledge is available')
    except KnowledgeError as exc:
        knowledge, knowledge_error = None, str(exc)
    if rag_enabled:
        if knowledge_error:
            rag_error = knowledge_error
            st.warning('RAG unavailable: ' + rag_error + '. Restore the reviewed knowledge files or switch RAG off in Settings.')
        else:
            st.success(f"RAG ready · {len(knowledge['records'])} reviewed official passages; the matching ones are sent to the AI.")
    try:
        repository = repository_for(root)
        records = repository.recommendations()
    except (ValueError, OSError, sqlite3.Error):
        st.error('Local recommendation storage is unavailable. Check storage permissions; existing analytics remain available.')
        return
    from smartbpm.eval_review import ledger_attempts
    evaluation_db = bool(ledger_attempts(repository.path))
    if evaluation_db:
        st.info('Evaluation review database: ' + repository.path.name + '. These proposals come from the Groq-only vs '
                f'Groq + RAG evaluation (final run: prompt v{PROMPT_VERSION}; v2.1 and v2.2 are pilots). Reviews here '
                'never touch the production database.')

    # --- Step 1 · Pick a problem ----------------------------------------------------------------------------------
    signature = (activity, include_ml, local_case and include_ml)
    with st.container(border=True):
        header = st.empty()
        if st.button('Load verified evidence', help='Recomputes the findings from the verified data. No AI request.'):
            try:
                with st.spinner('Verifying source provenance and retrieving analytical evidence...'):
                    package = retrieve(root, activity, include_ml, local_case and include_ml)
                st.session_state['rec_package'] = (signature, package)
            except (OSError, ValueError, TypeError, KeyError):
                st.session_state.pop('rec_package', None)
                st.error('Evidence unavailable or inconsistent. Regenerate the data/ML artifacts and verify Days 11–12; no findings were fabricated.')
        stored = st.session_state.get('rec_package')
        package = stored[1] if stored and stored[0] == signature else None
        problems, picked = [], None
        if package:
            for warning in package['unavailable']:
                st.warning(warning + '. Only the remaining verified historical evidence is available.')
            problems = [e for e in package['evidence'] if e['kind'] in PROBLEM_KINDS]
            ids = [e['evidence_id'] for e in problems]
            picked = st.session_state.get('rec_problem') if st.session_state.get('rec_problem') in ids else \
                (ids[0] if ids else None)
            if problems:
                st.caption('Each card is a pattern measured in the recorded declarations. Pick the one to work on.')
                for start in range(0, len(problems), 3):
                    for column, item in zip(st.columns(3), problems[start:start + 3]):
                        with column:
                            finding_card(item, picked=item['evidence_id'] == picked,
                                         key='rec_pick_' + item['evidence_id'])
            else:
                st.info('No repeated steps or waiting times were found in this scope. Change the scope in Settings.')
        with header.container():
            step_header(1, 'Pick a problem', status_text('done', f"{len(problems)} problems found") if package
                        else status_text('to do', 'click Load verified evidence'))
            if not package:
                st.caption('Evidence package: not loaded for this scope yet - click Load verified evidence')

    # --- Step 2 · See the evidence ----------------------------------------------------------------------------------
    selected, chosen, context, rag, blocked = [], None, None, None, []
    with st.container(border=True):
        header = st.empty()
        if package:
            lookup = {e['evidence_id']: e for e in package['evidence']}
            defaults = ([picked] if picked else []) + \
                [e['evidence_id'] for e in package['evidence'] if e['kind'] == 'historical_summary']
            with st.expander('What the AI will see (analysts can change this)', expanded=False):
                selected = st.multiselect('Evidence supplied to the analyst', list(lookup), default=defaults,
                    format_func=lambda eid: finding_text(lookup[eid])[0] + ' · ' + lookup[eid]['kind'] + ' · ' + eid,
                    key='rec_evidence_' + package['package_id'] + '_' + str(picked))
            chosen = select_evidence(package, selected)
            if knowledge is not None:  # local, no API request; shown whether or not RAG is on
                with st.spinner('Retrieving relevant documented context locally...'):
                    context = retrieve_context(knowledge, chosen)
                if rag_enabled:
                    rag = context  # only with RAG on are the passages sent to the AI
                    if not context['passages']:
                        rag_error = 'No relevant approved passages match this evidence selection'
            focus = next((lookup[eid] for eid in [picked] + selected if eid in selected and eid in lookup
                          and lookup[eid]['kind'] in PROBLEM_KINDS), None)
            numbers, rules = st.columns(2)
            with numbers:
                ui.evidence_badge('fact')
                if focus:
                    st.markdown('**' + finding_text(focus)[0] + '**')
                    finding_numbers(focus)
                else:
                    st.caption('No problem finding is selected; the AI would only see context.')
                others = [e for e in chosen['evidence'] if focus is None or e['evidence_id'] != focus['evidence_id']]
                if others:
                    st.caption('Also given to the AI as context: ' + '; '.join(finding_text(e)[0] for e in others) + '.')
            with rules:
                ui.evidence_badge('documentation')
                if context is None:
                    st.caption('Official passages unavailable: ' + knowledge_error + '.')
                elif not context['passages']:
                    if rag_enabled:
                        st.warning(rag_error + '. Select relevant process evidence or explicitly switch RAG off.')
                    else:
                        st.caption('No official passage matches this selection.')
                else:
                    st.markdown('**' + (PASSAGES_SENT if rag_enabled else PASSAGES_NOT_SENT) + '**')
                    st.caption('They describe the intended process; the numbers on the left are what actually '
                               'happened. Retrieved locally; no API request.')
                    show_passages(context)
                    st.caption('Knowledge version: ' + context['knowledge_version'][:16])
                # Repeats can be legitimate: state the official rule for every repetition problem,
                # whether or not RAG is on, unless the passage itself is already shown above.
                if focus and focus['kind'] == 'repetition' and not shows_rule(context):
                    ui.resubmission_rule()
        else:
            st.caption('Load the evidence in step 1 first.')
        if not rag_enabled:
            rag_status = status_text('off', (f"{len(context['passages'])} passages shown, not sent to the AI"
                                             if context is not None else 'measured numbers only'))
        elif rag_error:
            rag_status = status_text('blocked', rag_error)
        elif rag is not None:
            rag_status = status_text('on', f"{len(rag['passages'])} official passages")
        else:
            rag_status = status_text('on', 'load evidence to retrieve passages')
        with header.container():
            step_header(2, 'See the evidence', (status_text('done', 'numbers ready') if package
                        else status_text('to do', 'load evidence first')) + ' · Official documents: ' + rag_status)

    # --- Step 3 · Get an AI suggestion ----------------------------------------------------------------------------
    new_rid = st.session_state.get('rec_new_proposal')
    with st.container(border=True):
        header = st.empty()
        if not has_key:
            st.info(no_key_text(config))
        if package:
            if not has_key:
                blocked.append(f'no {name} API key found (see the box above)')
            if not selected:
                blocked.append('select at least one finding')
            if rag_enabled and (rag_error or rag is None):
                blocked.append('RAG has no usable sources for this selection (switch RAG off or change the evidence)')
            elif selected:
                estimate, limit = request_size(chosen, rag)
                if estimate > limit:
                    blocked.append(f'selection too large (about {estimate:,} of {limit:,} input tokens); select fewer findings')
            st.caption(f'Uses prompt v{PROMPT_VERSION} · model {config.model} · database {repository.path.name}. '
                       f'This click sends 1 request to {name} (no automatic retry); unchanged inputs reuse the saved result '
                       'without a request.')
            clicked = st.button('Generate recommendations', disabled=bool(blocked), type='primary',
                                help='Generate one concise hypothesis or reuse a saved result for these inputs.')
            if blocked:
                st.caption('Generate is disabled: ' + '; '.join(blocked) + '.')
            if clicked:
                try:
                    with st.spinner(f'Checking saved results or requesting a {name} hypothesis...'):
                        result, reused = generate_recommendations(chosen, client, repository, maximum=1, return_status=True, rag=rag)
                    st.info(f'Reused saved result; no {name} request made.' if reused else f'New {name} result received and validated.')
                    if result['output']['abstention_reason']:
                        st.warning('The AI declined to suggest a change: ' + result['output']['abstention_reason'])
                    else:
                        new_rid = result['generation_id'] + '-REC-1'
                        st.session_state['rec_new_proposal'] = new_rid
                        st.success('Validated suggestion saved as pending review. Decide on it in step 4.')
                except (ProviderError, RecommendationError) as exc:
                    st.error(str(exc))
                except (ValueError, OSError, sqlite3.Error):
                    st.error('Recommendation storage or evidence validation failed. No unvalidated output is displayed.')
        else:
            st.caption('Load the evidence in step 1 first.')
        records = visible(repository.recommendations(), show_fixtures)
        new_record = next((r for r in records if r['recommendation_id'] == new_rid), None)
        if new_record:
            proposal_card(new_record)
        if new_record:
            generate = status_text('done', 'new proposal saved')
        elif not has_key:
            generate = status_text('blocked', f'no {provider_label(config)} API key found')
        elif not package:
            generate = status_text('blocked', 'load evidence first')
        elif blocked:
            generate = status_text('blocked', '; '.join(blocked))
        else:
            generate = status_text('to do', 'click Generate recommendations')
        with header.container():
            step_header(3, 'Get an AI suggestion', generate)

    # --- Step 4 · Decide ------------------------------------------------------------------------------------------
    from smartbpm import interventions_catalog as catalogue
    from smartbpm.simulation_interventions import approved_specs, executable_specs
    specs = executable_specs(repository)
    with st.container(border=True):
        header = st.empty()
        cards = st.columns(4)
        cards[0].metric('Saved proposals' if not show_fixtures else 'Saved proposals (includes MOCK)', len(records))
        for column, state in zip(cards[1:], ['pending', 'approved', 'rejected']):
            column.metric(state.title(), sum(r['review_status'] == state for r in records))
        if new_record:
            records = [new_record] + [r for r in records if r is not new_record]
            st.success(f"New proposal ({new_record['review_status']}): {new_record['content']['title']}")
            st.markdown(f'[Go to its review form](#{anchor(new_rid)})')
        if not records:
            st.caption('No saved proposals yet. Get an AI suggestion in step 3.')
        for record in records:
            review_block(record, repository, new_rid)
        show_unreviewable(root, repository, evaluation_db)
        st.markdown('#### Approved hypotheses and simulation hand-off')
        st.caption('Approved real-model hypotheses with a supported change can be tried as retrospective what-if '
                   'scenarios in Simulation & Comparison. No results are estimated here.')
        approved = [r for r in records if r['review_status'] == 'approved']
        st.button('Continue to Simulation & Comparison', on_click=go_to_scenarios,
                  disabled=not any(not r['generation']['metadata']['mock'] for r in approved),
                  help='Use an approved supported real-model hypothesis for retrospective comparison.')
        if approved:
            st.dataframe([{'id': r['recommendation_id'], 'title': r['content']['title'],
                'parameter': r['content']['parameter'], 'target': r['content']['target_activity'],
                'mock': r['generation']['metadata']['mock']} for r in approved], hide_index=True, width='stretch')
        else:
            st.caption('No approved recommendations yet.')
        pending = sum(r['review_status'] == 'pending' for r in records)
        legacy = {s['recommendation_id'] for engine in catalogue.engines()
                  for s in approved_specs(repository, engine=engine) if s['support_status'] == 'legacy_blocked'}
        if not records:
            decide = status_text('blocked', 'no saved proposal yet')
        elif pending:
            decide = status_text('to do', f'{pending} pending')
        else:
            decide = status_text('done', f"{len(approved)} approved")
        if specs:
            run = status_text('ready', f'{len(specs)} approved proposal(s) can run')
        elif legacy:
            run = status_text('blocked', 'legacy approval needs a re-review with your name')
        else:
            run = status_text('blocked', 'approve a proposal first')
        with header.container():
            step_header(4, 'Decide', decide + ' · Simulation: ' + run)

    analyst_details(package, chosen, context, rag_enabled, rag_error, knowledge, new_record, records, specs,
                    repository, show_fixtures, config)


def review_block(record, repository, new_rid):
    """One saved proposal: candidate card, stored decision (✅) and the human review form."""
    rec = record['content']
    rid = record['recommendation_id']
    prefix = 'MOCK · ' if record['generation']['metadata']['mock'] else 'MODEL · '
    if record['legacy_approval']:
        prefix = LEGACY_LABEL + ' · ' + prefix
    if rid == new_rid:
        prefix = 'NEW · ' + prefix
    status = 'pending review' if record['review_status'] == 'pending' else record['review_status']
    st.markdown(f'<div id="{anchor(rid)}"></div>', unsafe_allow_html=True)
    with st.expander(prefix + rec['title'] + ' · ' + status, expanded=rid == new_rid):
        if record['legacy_approval']:
            st.warning(LEGACY_LABEL + ': this approval was recorded without a reviewer name (for example '
                       'approved in chat). Re-review it with the form below; the record is kept as it is.')
        if rid == new_rid:
            st.caption('The full suggestion is shown in step 3 above.')
        else:
            proposal_card(record)
        stored_decision(record)
        with st.form('review_' + rid):
            st.markdown('**Your decision**')
            reviewer = st.text_input('Reviewer name', value=record['reviewer'], key='reviewer_' + rid, max_chars=100)
            notes = st.text_area('Review notes', value=record['review_notes'], key='notes_' + rid, max_chars=2000)
            decision = st.selectbox('Review decision', ['pending', 'approved', 'rejected'],
                index=['pending', 'approved', 'rejected'].index(record['review_status']), key='decision_' + rid)
            checked = st.checkbox('I reviewed the evidence, assumptions, risks, and process-owner feasibility requirements', key='checked_' + rid)
            if st.form_submit_button('Save review'):
                if decision in ('approved', 'rejected') and not reviewer.strip():
                    st.error('Approve or reject requires the reviewer name.')
                elif decision == 'approved' and (not checked or not notes.strip()):
                    st.error('Approval requires the review checkbox and review notes.')
                else:
                    try:
                        repository.review(rid, decision, notes, reviewer)
                    except ValueError as exc:
                        st.error(str(exc) + '. Keep it pending or reject it.')
                    else:
                        st.rerun()


def analyst_details(package, chosen, context, rag_enabled, rag_error, knowledge, new_record, records, specs,
                    repository, show_fixtures, config):
    """Provider status, RAG state, hashes, prompt version, raw JSON, validation details and exports."""
    with ui.analyst_section():
        st.markdown('**Provider**')
        st.caption(f'{key_status()} · provider {config.provider} · model {config.model} · '
                   f'prompt v{PROMPT_VERSION} · database {repository.path}')
        st.markdown('**RAG**')
        if not rag_enabled:
            st.caption('RAG off · recommendations use calculated evidence only.')
        elif rag_error:
            st.caption('RAG blocked: ' + rag_error)
        elif knowledge is not None:
            st.caption(f"RAG on · {len(knowledge['records'])} reviewed domestic-context passages · knowledge "
                       f"{knowledge['version'][:16]}. Reviewed short official factual summaries. Unverified repository "
                       'findings and international-only research are excluded. Citation checks still require human '
                       'review of meaning.')
        st.markdown('**Evidence hashes**')
        st.caption('Evidence package: ' + (package['package_id'][:16] if package else
                                           'not loaded for this scope yet - click Load verified evidence'))
        if package:
            st.caption(f"Package {package['package_id']} · dataset SHA-256 {package['dataset_sha256']} · "
                       f"schema {package['schema_version']} · analysis {package['analysis_version']} · scope {package['scope']}")
            if chosen:
                st.caption('Selected evidence package: ' + chosen['package_id'])
            st.markdown('**Evidence inspector**')
            for item in package['evidence']:
                with st.expander(item['kind'] + ' · ' + item['evidence_id']):
                    show_evidence(item)
        if new_record:
            meta = new_record['generation']['metadata']
            st.markdown('**Latest suggestion: prompt and validation**')
            st.caption(f"{new_record['recommendation_id']} · prompt v{meta.get('prompt_version', 'unknown')} · "
                       f"prompt SHA-256 {meta.get('prompt_sha256', 'n/a')} · content hash "
                       f"{new_record['generation']['content_hash']}")
            st.write({k: meta.get(k) for k in ('quality_status', 'validation_attempts', 'validation_contract_sha256',
                                               'schema_version', 'evidence_schema_version', 'usage_by_attempt',
                                               'total_estimated_cost', 'configured_temperature', 'rag_code_sha256')})
            with st.expander('Raw validated JSON'):
                st.json(new_record['generation']['output'])
        if records:
            st.markdown('**Saved proposals**')
            st.dataframe([{'id': r['recommendation_id'], 'status': r['review_status'], 'reviewer': r['reviewer'],
                           'prompt': str(r['generation']['metadata'].get('prompt_version', 'unknown')),
                           'mock': r['generation']['metadata']['mock'],
                           'content_hash': r['generation']['content_hash'][:16]} for r in records],
                         hide_index=True, width='stretch')
            with st.expander('Review history (all proposals)'):
                st.write({r['recommendation_id']: r['review_history'] for r in records})
        st.markdown('**Exports**')
        if context is not None and context['passages']:
            st.download_button('Export retrieved source snapshot', canonical(context),
                file_name='smartbpm_rag_sources.json', mime='application/json')
        if chosen is not None:
            st.download_button('Export selected verified evidence', canonical(chosen),
                file_name='smartbpm_verified_evidence.json', mime='application/json')
        st.download_button('Export approved intervention specifications',
                           canonical(specs), file_name='smartbpm_intervention_specs.json',
                           mime='application/json', disabled=not specs)
        real_export = repository.export_approved()
        st.download_button('Export approved real-model recommendations', canonical(real_export),
                           file_name='smartbpm_approved_recommendations.json', mime='application/json',
                           disabled=not real_export['recommendations'])
        if show_fixtures:
            mock_export = repository.export_approved(allow_mock=True)
            mock_export['recommendations'] = [r for r in mock_export['recommendations'] if r['mock']]
            mock_export['contains_mock'] = bool(mock_export['recommendations'])
            st.download_button('Export approved MOCK examples (workflow testing only)', canonical(mock_export),
                               file_name='smartbpm_MOCK_recommendations.json', mime='application/json',
                               disabled=not mock_export['recommendations'])


def show_unreviewable(root, repository, evaluation_db):
    """Invalid answers (never stored as proposals) and abstentions: visible, never reviewable or approvable."""
    from smartbpm.eval_review import abstention_flags, invalid_attempts, pilot_attempt_count
    abstentions = [g for g in repository.generations() if not g['output']['recommendations']]
    if evaluation_db:
        invalid = invalid_attempts(repository.path, root, PROMPT_VERSION)
        st.markdown('#### Invalid – not reviewable')
        st.caption('These answers failed validation, so they were never stored as proposals. They cannot be approved '
                   'and can never reach the simulation. Shown for transparency only.')
        if not invalid:
            st.caption('No invalid answers under prompt v' + PROMPT_VERSION + '.')
        for row in invalid:
            proposal = row['proposal'] or {}
            with st.expander(f"INVALID · {row['selection_id']} · {row['arm']} · attempt {row['attempt_number']}"):
                st.write('Failure reasons:')
                for reason in row['failure_reasons']:
                    st.write('- ' + reason)
                if proposal:
                    st.write({'intervention': proposal['intervention_type'],
                              'transition_or_activity': proposal['transition_or_activity'],
                              'relative_change': proposal['relative_change'],
                              'source_citations': proposal['source_citations']})
                st.caption('Raw response: ' + row['raw_response_path'])
        pilot = pilot_attempt_count(repository.path, PROMPT_VERSION)
        if pilot:
            st.caption(f'{pilot} earlier attempt(s) under other prompt versions (the v2.1 pilot) are excluded from '
                       'this review and from the comparison.')
    if abstentions:
        st.markdown('#### Abstentions – not reviewable')
        for generation in abstentions:
            reason = generation['output']['abstention_reason']
            flags = abstention_flags(reason)
            version = str(generation['metadata'].get('prompt_version', 'unknown'))
            pilot = '' if version == PROMPT_VERSION else ' · pilot – excluded from the main comparison'
            with st.expander('ABSTENTION · prompt ' + version + pilot + (' · REVIEW FLAG' if flags else '')):
                st.write(reason)
                for flag in flags:
                    st.warning('Review flag: ' + flag)
