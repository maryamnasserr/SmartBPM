"""Human-controlled recommendation workbench; all model/repository logic is separate."""
import os
from pathlib import Path
import sqlite3

import streamlit as st

from smartbpm.recommendation_evidence import canonical, retrieve, select_evidence
from smartbpm.recommendation_llm import LLMClient, PROMPT_VERSION, ProviderError, groq_config, key_status, load_config
from smartbpm.recommendation_service import generate_recommendations
from smartbpm.recommendation_validation import RecommendationError
from smartbpm.recommendation_repository import RecommendationRepository
from smartbpm.rag_knowledge import KnowledgeError, load_knowledge
from smartbpm.rag_retrieval import retrieve_context
from smartbpm.rag_validation import retrieval_citation_summary


def repository_for(root):
    return RecommendationRepository(Path(os.environ.get('SMARTBPM_RECOMMENDATION_DB',
        str(Path(root)/'outputs/recommendations/recommendations.sqlite3'))))


def show_sources(context, citations=None):
    st.caption('Knowledge version: ' + context['knowledge_version'][:16])
    cited = {(c['source_id'],c['passage_id']) for c in citations} if citations is not None else None
    for passage in context['passages']:
        if cited is not None and (passage['source_id'],passage['passage_id']) not in cited:
            continue
        with st.expander(passage['title'] + ' · ' + passage['source_id'] + ' / ' + passage['passage_id']):
            st.caption('Documented context · ' + passage['authority'] + ' · scope: ' + passage['scope'])
            st.write(passage['text'])
            st.markdown('[Open source](' + passage['source_url'] + ')')
            st.caption('Location: ' + passage['locator'])
            st.caption('Limitations: ' + passage['limitations'])


def go_to_scenarios():
    st.session_state['navigation'] = 'Simulation & Comparison'
    st.session_state['section_Simulation & Comparison'] = 'Scenario Comparison'


NO_KEY_TEXT = ('Live generation is off: no Groq API key found. Add it to %USERPROFILE%\\.streamlit\\secrets.toml '
               '(see USER_GUIDE) and restart the app.')
STEPS = ('Load evidence', 'RAG (optional)', 'Generate', 'Review', 'Run in Scenario Comparison')
ICONS = {'done': '✅', 'ready': '✅', 'to do': '⬜', 'blocked': '⛔', 'off': '➖', 'on': '✅'}


def request_size(chosen, rag):
    """(estimated input tokens, limit): the same conservative check LLMClient.generate applies before sending."""
    import math
    from smartbpm.recommendation_llm import messages_for
    config = groq_config()
    estimate = math.ceil(len(canonical(messages_for(chosen, 1, rag=rag)).encode('utf-8')) / 3)
    return estimate, config.context_tokens - config.max_tokens - 256


def anchor(recommendation_id):
    return 'review-' + ''.join(c for c in recommendation_id if c.isalnum() or c == '-')


def show_steps(container, states):
    """The numbered 'How to use' strip; each state is (word, detail) with word in ICONS."""
    with container:
        st.markdown('**How to use**')
        for column, (number, name), (word, detail) in zip(st.columns(len(STEPS)), enumerate(STEPS, 1), states):
            column.markdown(f'**{number} {name}**  \n{ICONS[word]} {word}' + (f': {detail}' if detail else ''))


def render_recommendations(root, activities):
    st.subheader('AI Recommendations')
    st.caption('SmartBPM AI Process Improvement Analyst')
    steps_box = st.container()  # filled at the end, once every step's state is known
    st.info('Improvement hypotheses require human review. Approved repetition and observed-gap scenarios can be '
            'tested in Simulation & Comparison; business processes are not changed.')
    config = load_config()
    client = LLMClient(config)
    has_key = config.provider == 'groq'
    st.caption(key_status())  # where the key came from; never the key itself
    if not has_key:
        st.info(NO_KEY_TEXT)
    st.caption('Groq: openai/gpt-oss-20b. One request per click, no automatic retries. Saved results are reused for unchanged inputs. Only selected aggregate findings leave the backend.')
    rag_enabled = st.checkbox('Ground recommendations with documented process knowledge (RAG)',
        value=False, key='rec_rag_enabled', help='Local retrieval makes no API request. Review sources before explicitly generating.')
    knowledge, rag_error = None, None
    if rag_enabled:
        try:
            knowledge = load_knowledge(Path(root)/'data/rag_knowledge')
            if not knowledge['ready']:
                raise KnowledgeError('No approved domestic knowledge is available')
            st.success(f"RAG ready · {len(knowledge['records'])} reviewed domestic-context passages")
            st.caption('Reviewed short official factual summaries. Unverified repository findings and international-only research are excluded. Citation checks still require human review of meaning.')
        except KnowledgeError as exc:
            rag_error = str(exc)
            st.warning('RAG unavailable: ' + rag_error + '. Restore the reviewed knowledge files or switch RAG off explicitly.')
    else:
        st.caption('RAG off · recommendations use calculated evidence only.')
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
    else:
        st.caption('Review database: ' + repository.path.name)
    show_fixtures = st.checkbox('Show archived MOCK test fixtures', value=False,
        help='Archived workflow fixtures are not AI recommendations or evidence of model quality.')
    records = [r for r in records if show_fixtures or not r['generation']['metadata']['mock']]
    cards = [column.empty() for column in st.columns(4)]
    cards[0].metric('Saved proposals' if not show_fixtures else 'Saved proposals (includes MOCK)', len(records))
    for column, state in zip(cards[1:], ['pending', 'approved', 'rejected']):
        column.metric(state.title(), sum(r['review_status'] == state for r in records))
    st.markdown('### Prepare verified evidence')
    st.caption('This page uses its own explicit whole-case scope. Other sidebar filters do not change the evidence or frozen global ML validation results.')
    scope = st.selectbox('Process analysis scope', ['Full event log', 'Cases containing activity'])
    activity = st.selectbox('Scope activity', activities) if scope != 'Full event log' else None
    include_ml = st.checkbox('Include verified global ML and XAI evidence', value=True)
    local_case = st.checkbox('Include explanation for first historical validation case', value=False, disabled=not include_ml)
    signature = (activity, include_ml, local_case and include_ml)
    if st.button('Load verified evidence'):
        try:
            with st.spinner('Verifying source provenance and retrieving analytical evidence...'):
                package = retrieve(root, activity, include_ml, local_case and include_ml)
            st.session_state['rec_package'] = (signature, package)
        except (OSError, ValueError, TypeError, KeyError):
            st.session_state.pop('rec_package', None)
            st.error('Evidence unavailable or inconsistent. Regenerate the data/ML artifacts and verify Days 11–12; no findings were fabricated.')
    stored = st.session_state.get('rec_package')
    package = stored[1] if stored and stored[0] == signature else None
    st.caption('Evidence package: ' + (package['package_id'][:16] if package else
                                       'not loaded for this scope yet - click Load verified evidence'))
    selected, rag, blocked = [], None, []
    if package:
        for warning in package['unavailable']:
            st.warning(warning + '. Only the remaining verified historical evidence is available.')
        options = [e['evidence_id'] for e in package['evidence']]
        lookup = {e['evidence_id']: e for e in package['evidence']}
        defaults = [e['evidence_id'] for e in package['evidence'] if e['kind'] in ('historical_summary', 'repetition', 'observed_gap')][:4]
        selected = st.multiselect('Evidence supplied to the analyst', options, default=defaults,
            format_func=lambda eid: lookup[eid]['kind'] + ' · ' + ', '.join(lookup[eid]['activities']) + ' · ' + eid,
            key='rec_evidence_' + package['package_id'])
        chosen = select_evidence(package, selected)
        rag = None
        if rag_enabled and knowledge is not None:
            with st.spinner('Retrieving relevant documented context locally...'):
                rag = retrieve_context(knowledge, chosen)
            st.markdown('### Relevant process knowledge')
            if rag['passages']:
                st.caption('Review these sources before generating. Documentation supplies context; observed measurements remain in the evidence inspector.')
                show_sources(rag)
                st.download_button('Export retrieved source snapshot', canonical(rag),
                    file_name='smartbpm_rag_sources.json', mime='application/json')
            else:
                rag_error = 'No relevant approved passages match this evidence selection'
                st.warning(rag_error + '. Select relevant process evidence or explicitly switch RAG off.')
        st.download_button('Export selected verified evidence', canonical(chosen),
            file_name='smartbpm_verified_evidence.json', mime='application/json')
        if not has_key:
            blocked.append('no Groq API key found (see the box above)')
        if not selected:
            blocked.append('select at least one finding')
        if rag_enabled and (rag_error or rag is None):
            blocked.append('RAG has no usable sources for this selection (switch RAG off or change the evidence)')
        elif selected:
            estimate, limit = request_size(chosen, rag)
            if estimate > limit:
                blocked.append(f'selection too large (about {estimate:,} of {limit:,} input tokens); select fewer findings')
        st.caption(f'Uses prompt v{PROMPT_VERSION} · model {groq_config().model} · database {repository.path.name}. '
                   'This click sends 1 request to Groq (no automatic retry); unchanged inputs reuse the saved result '
                   'without a request.')
        clicked = st.button('Generate recommendations', disabled=bool(blocked),
                            help='Generate one concise hypothesis or reuse a saved result for these inputs.')
        if blocked:
            st.caption('Generate is disabled: ' + '; '.join(blocked) + '.')
        if clicked:
            try:
                with st.spinner('Checking saved results or requesting a Groq hypothesis...'):
                    result, reused = generate_recommendations(chosen, client, repository, maximum=1, return_status=True, rag=rag)
                st.info('Reused saved result; no Groq request made.' if reused else 'New Groq result received and validated.')
                if result['output']['abstention_reason']:
                    st.warning(result['output']['abstention_reason'])
                else:
                    st.session_state['rec_new_proposal'] = result['generation_id'] + '-REC-1'
                    st.success('Validated recommendation saved as pending review. It is shown first under '
                               'Recommendation review.')
                records = repository.recommendations()
                records = [r for r in records if show_fixtures or not r['generation']['metadata']['mock']]
                cards[0].metric('Saved proposals' if not show_fixtures else 'Saved proposals (includes MOCK)', len(records))
                for column, state in zip(cards[1:], ['pending', 'approved', 'rejected']):
                    column.metric(state.title(), sum(r['review_status'] == state for r in records))
            except (ProviderError, RecommendationError) as exc:
                st.error(str(exc))
            except (ValueError, OSError, sqlite3.Error):
                st.error('Recommendation storage or evidence validation failed. No unvalidated output is displayed.')
        st.markdown('### Evidence inspector')
        for item in package['evidence']:
            with st.expander(item['kind'] + ' · ' + item['evidence_id']):
                show_evidence(item)
    st.markdown('### Recommendation review')
    new_rid = st.session_state.get('rec_new_proposal')
    new_record = next((r for r in records if r['recommendation_id'] == new_rid), None)
    if new_record:
        records = [new_record] + [r for r in records if r is not new_record]
        st.success(f"New proposal ({new_record['review_status']}): {new_record['content']['title']}")
        st.markdown(f'[Go to its review form](#{anchor(new_rid)})')
    for record in records:
        rec = record['content']
        rid = record['recommendation_id']
        label = 'MOCK · ' if record['generation']['metadata']['mock'] else 'MODEL · '
        if record['legacy_approval']:
            label = LEGACY_LABEL + ' · ' + label
        if rid == new_rid:
            label = 'NEW · ' + label
        status_text = 'pending review' if record['review_status'] == 'pending' else record['review_status']
        st.markdown(f'<div id="{anchor(rid)}"></div>', unsafe_allow_html=True)
        with st.expander(label + rec['title'] + ' · ' + status_text, expanded=rid == new_rid):
            st.caption(rid + ' · prompt ' + str(record['generation']['metadata'].get('prompt_version', 'unknown')))
            if record['legacy_approval']:
                st.warning(LEGACY_LABEL + ': this approval was recorded without a reviewer name (for example '
                           'approved in chat). Re-review it with the form below; the record is kept as it is.')
            st.markdown('**Intervention:** ' + intervention_text(rec))
            st.caption('Abstention review flag: not applicable (this is a proposal, not an abstention).')
            st.markdown('**Why did SmartBPM recommend this?**')
            saved_context = record['generation']['metadata'].get('rag')
            if saved_context is not None:
                st.markdown('**Relevant documented knowledge and source citations**')
                summary = retrieval_citation_summary(saved_context, rec.get('source_citations', []))
                st.caption(f"Retrieved {len(summary['retrieved'])}: {', '.join(summary['retrieved']) or 'none'} · "
                           f"Cited {len(summary['cited'])}: {', '.join(summary['cited']) or 'none'}")
                show_sources(saved_context, rec.get('source_citations', []))
                st.caption('These are the sources saved with this generation. Citation identity is checked; factual entailment and applicability need human review.')
            else:
                st.caption('Generated without document retrieval. No external source citations were supplied.')
            st.markdown('**Observed problem — exact retrieved findings**')
            for evidence in record['evidence_provenance']:
                show_evidence(evidence)
            st.markdown('**Suggested change**')
            st.write(rec['suggested_change'])
            st.markdown('**Expected mechanism (hypothesis)**')
            st.write(rec['expected_mechanism'])
            st.write(rec['expected_direction'])
            st.markdown('**Assumptions, risks, and uncertainty**')
            for field in ('assumptions', 'risks', 'uncertainty'):
                st.write(field.title() + ': ' + ' '.join(rec[field]))
            st.markdown('**Proposed simulation input — not an evaluated benefit**')
            st.write({'intervention': rec['intervention_type'], 'parameter': rec['parameter'],
                      'target': rec['target_activity'], 'affected_activities': rec['affected_activities']})
            st.dataframe(rec['proposed_scenarios'], hide_index=True, width='stretch')
            from smartbpm import interventions_catalog as catalogue
            st.caption('Executable as: ' + catalogue.entry(rec['intervention_type'])['mechanism'] + ' No causal duration benefit is estimated.')
            with st.form('review_' + rid):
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
            with st.expander('Review history'):
                st.write(record['review_history'])
    show_unreviewable(root, repository, evaluation_db)
    st.markdown('### Approved hypotheses and simulation hand-off')
    st.caption('Approved real-model hypotheses with a supported intervention type can be run as retrospective reweighting scenarios in Simulation & Comparison. Exports below contain no simulation results.')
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
    from smartbpm.simulation_interventions import executable_specs
    specs = executable_specs(repository)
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
    show_steps(steps_box, step_states(package, rag_enabled, rag_error, rag, has_key, blocked, new_record, records,
                                      specs, repository))


def step_states(package, rag_enabled, rag_error, rag, has_key, blocked, new_record, records, specs, repository):
    """(word, detail) per step of the 'How to use' strip."""
    from smartbpm import interventions_catalog as catalogue
    from smartbpm.simulation_interventions import approved_specs
    evidence = ('done', f"{len(package['evidence'])} verified findings") if package else \
        ('to do', 'click Load verified evidence')
    if not rag_enabled:
        rag_state = ('off', 'evidence only')
    elif rag_error:
        rag_state = ('blocked', rag_error)
    elif rag is not None:
        rag_state = ('on', f"{len(rag['passages'])} sources")
    else:
        rag_state = ('on', 'load evidence to retrieve sources')
    if new_record:
        generate = ('done', 'new proposal saved')
    elif not has_key:
        generate = ('blocked', 'no Groq API key found')
    elif not package:
        generate = ('blocked', 'load evidence first')
    elif blocked:
        generate = ('blocked', '; '.join(blocked))
    else:
        generate = ('to do', 'click Generate recommendations')
    pending = sum(r['review_status'] == 'pending' for r in records)
    approved = sum(r['review_status'] == 'approved' for r in records)
    if not records:
        review = ('blocked', 'no saved proposal yet')
    elif pending:
        review = ('to do', f'{pending} pending')
    else:
        review = ('done', f'{approved} approved')
    legacy = {s['recommendation_id'] for engine in catalogue.engines()
              for s in approved_specs(repository, engine=engine) if s['support_status'] == 'legacy_blocked'}
    if specs:
        run = ('ready', f'{len(specs)} approved proposal(s) can run')
    elif legacy:
        run = ('blocked', 'legacy approval needs a re-review with your name')
    else:
        run = ('blocked', 'approve a proposal first')
    return [evidence, rag_state, generate, review, run]



LEGACY_LABEL = 'Legacy approval – re-review required'


def intervention_text(rec):
    """Type, transition (source → target) or repeated activity, and scenario sizes in plain words."""
    sizes = ', '.join(f"{s['name']} {s['relative_change']:+.0%}" for s in rec['proposed_scenarios'])
    if rec['intervention_type'] == 'observed_gap_scale_adjustment':
        return f"shorten the recorded gap on {' → '.join(rec['affected_activities'])} ({sizes})"
    return f"reduce repetition of {rec['target_activity']} ({sizes})"


def show_unreviewable(root, repository, evaluation_db):
    """Invalid answers (never stored as proposals) and abstentions: visible, never reviewable or approvable."""
    from smartbpm.eval_review import abstention_flags, invalid_attempts, pilot_attempt_count
    from smartbpm.recommendation_llm import PROMPT_VERSION
    abstentions = [g for g in repository.generations() if not g['output']['recommendations']]
    if evaluation_db:
        invalid = invalid_attempts(repository.path, root, PROMPT_VERSION)
        st.markdown('### Invalid – not reviewable')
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
        st.markdown('### Abstentions – not reviewable')
        for generation in abstentions:
            reason = generation['output']['abstention_reason']
            flags = abstention_flags(reason)
            version = str(generation['metadata'].get('prompt_version', 'unknown'))
            pilot = '' if version == PROMPT_VERSION else ' · pilot – excluded from the main comparison'
            with st.expander('ABSTENTION · prompt ' + version + pilot + (' · REVIEW FLAG' if flags else '')):
                st.write(reason)
                for flag in flags:
                    st.warning('Review flag: ' + flag)


def show_evidence(item):
    st.caption(item['evidence_id'] + ' · ' + item['kind'])
    st.write(item['facts'])
    st.caption('Method: ' + item['method'])
    st.caption('Source: ' + item['source'] + ' · analysis ' + item['analysis_version'] + ' · SHA-256 ' + item['source_sha256'])
    st.caption('Limitations: ' + ' '.join(item['limitations']))
