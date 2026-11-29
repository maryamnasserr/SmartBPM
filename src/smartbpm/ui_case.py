"""Declaration history with explicit reference population and gap rules.

``case_picker`` + ``render_case_story`` form the plain-language "story of one
declaration" on the Process Discovery page; ``render_case_details`` keeps the
technical case explorer (timeline chart, raw table, downloads) for the analyst section.
"""
import pandas as pd
import streamlit as st
import plotly.graph_objects as go
from smartbpm.business_view import ACTIVITY_LABELS
from smartbpm.dashboard import C, csv_bytes


def case_history(events, case_id):
    history = events.loc[events[C.case].eq(case_id)].sort_values([C.timestamp, '_source_order'], kind='stable').copy()
    history['Gap since preceding event (days)'] = history[C.timestamp].diff().dt.total_seconds() / 86400
    return history


def case_picker(cases):
    """Search box and declaration selector. Returns (case_id or None, matching case rows)."""
    query = st.text_input('Search by declaration ID', key='case_search', help='Matches any part of an actual ID, ignoring letter case.')
    matches = cases.loc[cases[C.case].str.contains(query, case=False, regex=False, na=False)]
    st.caption(f'{len(matches):,} matching declarations within the historical filters.')
    if matches.empty:
        st.info('No declaration matches. Clear the search or reset the historical filters.')
        st.button('Clear search', on_click=lambda: st.session_state.update(case_search=''))
        return None, matches
    return st.selectbox('Select a declaration', matches[C.case].tolist(), key='case_select'), matches


def render_case_story(cases, case_id, history):
    """Plain headline numbers and one sentence for the selected declaration."""
    row = cases.set_index(C.case).loc[case_id]
    cols = st.columns(3)
    cols[0].metric('Steps recorded', len(history), border=True)
    cols[1].metric('Days from first to last step', f'{row.elapsed_days:.1f}', border=True,
                   help='Calendar time, including waiting, nights and weekends.')
    percentile = float(cases.elapsed_days.le(row.elapsed_days).mean())
    cols[2].metric('Declarations as fast or faster', f'{percentile:.0%}', border=True,
                   help='Share of the matching declarations (including this one) whose span is equal or shorter.')
    first, last = (ACTIVITY_LABELS.get(a, a) for a in (row.start_activity, row.end_activity))
    st.write(f'It starts with **{first}** and its last recorded step is **{last}**, '
             f'{row.elapsed_days:.1f} days later (typical: {cases.elapsed_days.median():.1f} days). '
             'The last recorded step is not necessarily the final outcome.')


def render_case_details(events, cases, case_id, matches):
    """Technical case explorer: timeline chart, raw event table and downloads."""
    st.subheader('What happened to this declaration?')
    if case_id is None:
        st.caption('Select a declaration in "The story of one declaration" above.')
        return
    row = cases.set_index(C.case).loc[case_id]
    history = case_history(events, case_id)
    cols = st.columns(3)
    cols[0].metric('Recorded events', len(history))
    cols[1].metric('Time from first to last event (days)', f'{row.elapsed_days:.2f}')
    percentile = float(cases.elapsed_days.le(row.elapsed_days).mean())
    cols[2].metric('Reference cases with equal or shorter spans', f'{percentile:.1%}', help='Empirical percentile within all declarations matching the historical filters, including this declaration and ties.')
    st.write(f'**First recorded:** {row.start_timestamp} · **Last recorded:** {row.end_timestamp}')
    st.write(f'**Last recorded activity:** {row.end_activity}. This is a recorded endpoint, not a verified business outcome.')
    rejections = int(history[C.activity].str.contains('REJECTED', regex=False).sum())
    repeats = len(history) - history[C.activity].nunique()
    st.markdown('#### What happened in this declaration?')
    st.write(f'The recorded history starts with {row.start_activity} and ends with {row.end_activity}. It contains {repeats} activity occurrences beyond the first occurrence of each activity and {rejections} rejection-labelled events. Its observed span is {row.elapsed_days:.2f} days, compared with a median of {cases.elapsed_days.median():.2f} days among {len(cases):,} matching declarations.')
    st.markdown('#### Recorded timeline')
    st.caption('Read top to bottom. All timestamps are UTC. Equal timestamps retain source order without establishing causal order. Gaps include waiting and unrecorded activity; their causes are unknown.')
    display = history[[C.activity, C.timestamp, C.resource, 'Gap since preceding event (days)']].rename(columns={C.activity:'Activity', C.timestamp:'Timestamp (UTC)', C.resource:'Recorded resource'})
    positions = list(range(1, len(history) + 1))
    gaps = history['Gap since preceding event (days)'].map(lambda x: 'Unavailable (first recorded event)' if pd.isna(x) else f'{x:.6f} days')
    custom = list(zip(history[C.activity].astype(str), history[C.resource].fillna('Not recorded').astype(str), gaps))
    timeline = go.Figure(go.Scatter(
        x=history[C.timestamp], y=positions, mode='lines+markers',
        marker=dict(size=9, color='#087f8c'), line=dict(color='#668bab', width=2),
        customdata=custom,
        hovertemplate='Event %{y}: %{customdata[0]}<br>%{x}<br>Resource: %{customdata[1]}<br>Previous gap: %{customdata[2]}<extra></extra>'))
    timeline.update_layout(title='When each recorded event occurred', xaxis_title='Recorded timestamp (UTC)',
        yaxis_title='Event number in recorded order', yaxis=dict(autorange='reversed', dtick=1),
        height=min(650, max(300, len(history) * 24)), template='plotly_white', showlegend=False)
    st.plotly_chart(timeline, width='stretch', key='case_timeline')
    st.caption('Markers represent recorded events; the connecting line follows timestamp/source order and does not establish causality. Hover for activity, resource and the preceding gap.')
    st.dataframe(display, hide_index=True, width='stretch')
    st.caption('The first gap is unavailable because no preceding event is recorded. Resource categories do not identify individual employees. No gap is classified as abnormal without a validated comparison rule.')
    st.download_button('Download this recorded history', csv_bytes(history), 'declaration_history.csv', 'text/csv', on_click='ignore')
    with st.expander('Inspect matching case summaries'):
        st.dataframe(matches, hide_index=True, width='stretch')
        st.download_button('Download selected case summary', csv_bytes(cases), 'smartbpm_selected_cases.csv', 'text/csv', on_click='ignore')
