"""Human-controlled recommendation workbench; all model/repository logic is separate."""
from dataclasses import replace
import json
import os
from pathlib import Path
import sqlite3
from urllib.parse import urlsplit

import streamlit as st

from smartbpm.recommendation_evidence import canonical, retrieve, select_evidence
from smartbpm.recommendation_llm import LLMClient, ProviderError, load_config
from smartbpm.recommendation_repository import RecommendationRepository
from smartbpm.recommendation_service import generate_recommendations
from smartbpm.recommendation_validation import RecommendationError


def repository_for(root):
    return RecommendationRepository(Path(os.environ.get('SMARTBPM_RECOMMENDATION_DB',
        str(Path(root)/'outputs/recommendations/recommendations.sqlite3'))))


def render_recommendations(root, activities):
    st.subheader('AI Recommendations')
    st.caption('SmartBPM AI Process Improvement Analyst')
    st.info('Improvement hypotheses require human review. No process changes or simulation are executed.')
    try:
        secrets = dict(st.secrets) if st.secrets else {}
    except (FileNotFoundError, st.errors.StreamlitSecretNotFoundError):
        secrets = {}
    try:
        config = load_config(secrets)
        repository = repository_for(root)
        records = repository.recommendations()
    except (ValueError, OSError, sqlite3.Error):
        st.error('Configuration or local recommendation storage is invalid. Check settings and storage permissions; existing analytics remain available.')
        return
    mode = st.radio('Generation mode', ['Configured provider', 'Offline mock (no LLM)'], horizontal=True, key='rec_mode')
    mock = mode == 'Offline mock (no LLM)'
    active = replace(config, provider='mock') if mock else config
    client = LLMClient(active)
    st.write('Selected model: ' + ('deterministic-fixture-v1 — MOCK' if mock else config.model))
    status_key = canonical([config.provider, config.model, config.base_url])
    if mock or config.provider == 'mock':
        st.warning('MOCK responses only. This mode tests the workflow and is not evidence of LLM recommendation quality.')
    else:
        if st.button('Check provider connection'):
            st.session_state['rec_connection'] = (status_key, client.status())
        saved_status = st.session_state.get('rec_connection')
        if saved_status and saved_status[0] == status_key:
            status = saved_status[1]
            (st.success if status['model_available'] else st.warning)(status['message'])
        else:
            st.caption('Connection status: not checked. A reachable server is not a verified generation call.')
    live = [g for g in repository.generations() if g['metadata'].get('live_call_succeeded')]
    st.caption('Validated real-model generations stored: ' + str(len(live)))
    cards = st.columns(4)
    cards[0].metric('Recommendations (includes mocks)', len(records))
    for column, state in zip(cards[1:], ['pending', 'approved', 'rejected']):
        column.metric(state.title(), sum(r['review_status'] == state for r in records))
    with st.expander('Local Ollama setup and connection help'):
        st.markdown('Install Ollama when ready, then run the commands below. No API key is required. Start with one suggestion and a small evidence selection on an 8 GB laptop. If memory is tight, use the smaller model. Availability and speed depend on free memory and hardware.')
        st.code('ollama pull qwen3:4b\n# If needed instead:\nollama pull qwen3:1.7b\n# Start the server only if it is not already running:\nollama serve', language='powershell')
        st.code('$env:SMARTBPM_LLM_PROVIDER="ollama"\n$env:SMARTBPM_LLM_BASE_URL="http://localhost:11434"\n$env:SMARTBPM_LLM_MODEL="qwen3:4b"\n.\\.venv\\Scripts\\python.exe -m streamlit run app.py', language='powershell')
        st.markdown('See [the setup guide](https://docs.ollama.com/quickstart) and `docs/DAY13_15_LLM_RECOMMENDATIONS.md`. Calls disable thinking, use a bounded context, and unload the model after generation. No automatic model installation or paid-provider fallback occurs.')
    st.markdown('### Generate recommendations')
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
    st.caption('Evidence package: ' + (package['package_id'][:16] if package else 'not loaded for this scope'))
    if package:
        for warning in package['unavailable']:
            st.warning(warning + '. Only the remaining verified historical evidence is available.')
        options = [e['evidence_id'] for e in package['evidence']]
        lookup = {e['evidence_id']: e for e in package['evidence']}
        defaults = [e['evidence_id'] for e in package['evidence'] if e['kind'] == 'repetition'][:1]
        selected = st.multiselect('Evidence supplied to the analyst', options, default=defaults,
            format_func=lambda eid: lookup[eid]['kind'] + ' · ' + ', '.join(lookup[eid]['activities']) + ' · ' + eid,
            key='rec_evidence_' + package['package_id'])
        maximum = st.slider('Maximum suggestions', 1, 3, 1)
        remote = urlsplit(active.base_url).hostname not in ('localhost', '127.0.0.1', '::1') and active.provider != 'mock'
        consent = st.checkbox('Send the selected aggregate evidence to the configured external provider; charges may apply', value=False) if remote else True
        if st.button('Generate recommendations', disabled=not selected or not consent, type='primary'):
            try:
                chosen = select_evidence(package, selected)
                # Refuse stale evidence rather than silently modifying a reviewed snapshot.
                fresh = select_evidence(retrieve(root, activity, include_ml, local_case and include_ml), selected)
                if fresh['package_id'] != chosen['package_id']:
                    raise ValueError('Stale evidence')
                with st.spinner('Generating and validating proposals. No process changes are executed...'):
                    generation = generate_recommendations(chosen, client, repository, maximum)
                st.session_state['rec_last_generation'] = generation['generation_id']
                st.rerun()
            except (ProviderError, RecommendationError) as exc:
                st.error(str(exc))
            except (ValueError, OSError, KeyError, TypeError, sqlite3.Error):
                st.error('Evidence or storage changed. Reload verified evidence before trying again.')
        st.markdown('### Evidence inspector')
        for item in package['evidence']:
            with st.expander(item['kind'] + ' · ' + item['evidence_id']):
                show_evidence(item)
    last = st.session_state.get('rec_last_generation')
    for generation in repository.generations():
        if generation['generation_id'] == last:
            meta = generation['metadata']
            st.success('MOCK workflow completed; not real AI output.' if meta['mock'] else 'A real provider call returned a mechanically validated result; human quality review is still required.')
            if generation['output']['abstention_reason']:
                st.info('Analyst abstained: ' + generation['output']['abstention_reason'])
            st.write({'model': meta['model'], 'usage_by_attempt': meta['usage_by_attempt'],
                      'estimated_API_cost': meta['total_estimated_cost']})
    st.markdown('### Recommendation review')
    for record in records:
        rec = record['content']
        rid = record['recommendation_id']
        label = 'MOCK · ' if record['generation']['metadata']['mock'] else 'MODEL · '
        with st.expander(label + rec['title'] + ' · ' + record['review_status'], expanded=False):
            st.caption(rid)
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
            st.caption('Schema-compatible, pending semantic/feasibility review. Simulation does not yet support or evaluate these changes.')
            with st.form('review_' + rid):
                notes = st.text_area('Review notes', value=record['review_notes'], key='notes_' + rid, max_chars=2000)
                decision = st.selectbox('Review decision', ['pending', 'approved', 'rejected'],
                    index=['pending', 'approved', 'rejected'].index(record['review_status']), key='decision_' + rid)
                checked = st.checkbox('I reviewed the evidence, assumptions, risks, and process-owner feasibility requirements', key='checked_' + rid)
                if st.form_submit_button('Save review'):
                    if decision == 'approved' and (not checked or not notes.strip()):
                        st.error('Approval requires the review checkbox and review notes.')
                    else:
                        repository.review(rid, decision, notes)
                        st.rerun()
            with st.expander('Review history'):
                st.write(record['review_history'])
    st.markdown('### Prepared for Future Simulation — Not Yet Evaluated')
    approved = [r for r in records if r['review_status'] == 'approved']
    if approved:
        st.dataframe([{'id': r['recommendation_id'], 'title': r['content']['title'],
            'parameter': r['content']['parameter'], 'target': r['content']['target_activity'],
            'mock': r['generation']['metadata']['mock']} for r in approved], hide_index=True, width='stretch')
    else:
        st.caption('No approved recommendations yet.')
    real_export = repository.export_approved()
    st.download_button('Export approved real-model recommendations', canonical(real_export),
                       file_name='smartbpm_approved_recommendations.json', mime='application/json',
                       disabled=not real_export['recommendations'])
    mock_export = repository.export_approved(allow_mock=True)
    mock_export['recommendations'] = [r for r in mock_export['recommendations'] if r['mock']]
    mock_export['contains_mock'] = bool(mock_export['recommendations'])
    st.download_button('Export approved MOCK examples (workflow testing only)', canonical(mock_export),
                       file_name='smartbpm_MOCK_recommendations.json', mime='application/json',
                       disabled=not mock_export['recommendations'])


def show_evidence(item):
    st.caption(item['evidence_id'] + ' · ' + item['kind'])
    st.write(item['facts'])
    st.caption('Method: ' + item['method'])
    st.caption('Source: ' + item['source'] + ' · analysis ' + item['analysis_version'] + ' · SHA-256 ' + item['source_sha256'])
    st.caption('Limitations: ' + ' '.join(item['limitations']))
