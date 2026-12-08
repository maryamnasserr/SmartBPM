"""Read-only data tools that LLM-B can call before it writes a plan ("look at the data first").

Every tool answers from the EARLIER / training period only (the caller builds `DataTools` from those traces; the locked
ML test partition and the later evaluation period are never passed in). Answers are small JSON objects with counts and
summary numbers, never raw case rows or case ids. Inputs are structured (no free predicates, no code), so nothing the
model writes is evaluated.

`TOOL_DEFINITIONS` are in the provider-neutral form used by `llm_providers` (name, description, JSON-schema
parameters); strict mode needs every property listed as required, so optional inputs accept null.
"""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from smartbpm.pathway.profile import DEFAULT_N_MIN, LogProfile

DATA_TOOLS_VERSION = 'pcp-data-tools-1.0'
MAX_LIST = 15
MAX_CALLS_DEFAULT = 8


def _r(value, digits=2):
    return None if value is None or (isinstance(value, float) and not np.isfinite(value)) else round(float(value), digits)


def _names(description):
    return {'type': ['array', 'null'], 'items': {'type': 'string'}, 'description': description}


SELECTOR_PARAM = {
    'type': 'object', 'description': 'Which cases (same fields as the plan case_selector, adoption share ignored).',
    'properties': {
        'contains': _names('Cases containing all these activities.'),
        'excludes': _names('Cases containing none of these activities.'),
        'attribute_filters': {'type': ['array', 'null'], 'items': {
            'type': 'object', 'properties': {'name': {'type': 'string'},
                                             'op': {'enum': ['<', '<=', '>', '>=', '==', '!=']},
                                             'value': {'type': ['number', 'string']}},
            'required': ['name', 'op', 'value']}},
        'ml_flagged': {'type': ['boolean', 'null']}},
    'required': ['contains', 'excludes', 'attribute_filters', 'ml_flagged']}

TOOL_DEFINITIONS = [
    {'name': 'list_activities', 'description': 'All activities with the number of cases containing them and how many '
                                               'cases repeat them (rework).',
     'parameters': {'type': 'object', 'properties': {}, 'required': []}},
    {'name': 'next_steps', 'description': 'What directly follows an activity: successors, case counts, median and p90 '
                                          'waiting time in hours.',
     'parameters': {'type': 'object', 'properties': {'activity': {'type': 'string'}}, 'required': ['activity']}},
    {'name': 'edge_stats', 'description': 'Statistics of one directly-follows relation source -> target.',
     'parameters': {'type': 'object', 'properties': {'source': {'type': 'string'}, 'target': {'type': 'string'}},
                    'required': ['source', 'target']}},
    {'name': 'bypass_stats', 'description': 'If an activity were removed: its most frequent neighbours and how many '
                                            'real cases go directly from that predecessor to that successor.',
     'parameters': {'type': 'object', 'properties': {'activity': {'type': 'string'}}, 'required': ['activity']}},
    {'name': 'loop_stats', 'description': 'Cases that repeat an activity and the days between its first and last '
                                          'occurrence.',
     'parameters': {'type': 'object', 'properties': {'activity': {'type': 'string'}}, 'required': ['activity']}},
    {'name': 'variant_lookup', 'description': 'Most frequent complete paths (optionally containing / excluding '
                                              'activities) with case counts and median duration in days.',
     'parameters': {'type': 'object', 'properties': {'contains': _names('Activities the path must contain.'),
                                                     'excludes': _names('Activities the path must not contain.')},
                    'required': ['contains', 'excludes']}},
    {'name': 'path_cases', 'description': 'How many cases follow exactly this remaining path from the first occurrence '
                                          'of from_activity (needed for REROUTE).',
     'parameters': {'type': 'object', 'properties': {'from_activity': {'type': 'string'},
                                                     'to_path': {'type': 'array', 'items': {'type': 'string'}}},
                    'required': ['from_activity', 'to_path']}},
    {'name': 'count_cases', 'description': 'How many cases a case selector hits, and their median duration in days.',
     'parameters': {'type': 'object', 'properties': {'selector': SELECTOR_PARAM}, 'required': ['selector']}},
    {'name': 'attribute_summary', 'description': 'Distribution of a case attribute (e.g. amount): quantiles and count.',
     'parameters': {'type': 'object', 'properties': {'name': {'type': 'string'}}, 'required': ['name']}},
    {'name': 'ml_flag_stats', 'description': 'How many cases the ML model flags as likely long-running (out-of-fold).',
     'parameters': {'type': 'object', 'properties': {}, 'required': []}},
]
TOOL_NAMES = tuple(t['name'] for t in TOOL_DEFINITIONS)


@dataclass
class DataTools:
    profile: LogProfile
    durations_days: pd.Series                   # index case id (str) -> total duration in days
    loop_days: dict                             # activity -> array of days between first and last occurrence
    max_calls: int = MAX_CALLS_DEFAULT
    calls: list = field(default_factory=list)   # provenance: every call, its arguments and its answer
    version: str = DATA_TOOLS_VERSION

    @classmethod
    def from_traces(cls, traces, case_attributes=None, ml_flagged=None, n_min=DEFAULT_N_MIN, max_calls=MAX_CALLS_DEFAULT):
        profile = LogProfile.from_traces(traces, case_attributes=case_attributes, ml_flagged=ml_flagged, n_min=n_min)
        ordered = traces.sort_values(['case_id', 'pos'], kind='stable')
        ts = pd.to_datetime(ordered.ts, utc=True)
        span = ts.groupby(ordered.case_id.astype(str)).agg(['first', 'last'])
        durations = (span['last'] - span['first']).dt.total_seconds() / 86_400
        loop_days = {}
        for activity in profile.repeat_cases:
            hits = ordered.loc[ordered.activity.eq(activity)].assign(ts=ts)
            grouped = hits.groupby('case_id').ts
            spread = (grouped.max() - grouped.min()).dt.total_seconds() / 86_400
            loop_days[activity] = spread[grouped.size() > 1].to_numpy()
        profile.cases.index = profile.cases.index.astype(str)
        return cls(profile, durations, loop_days, max_calls)

    # --- dispatcher (what the LLM loop calls) ------------------------------------------------------------------------
    def call(self, name, arguments):
        """Answer one tool call. Never raises for bad input: errors come back as {'error': ...}."""
        if len(self.calls) >= self.max_calls:
            answer = {'error': f'Tool budget of {self.max_calls} calls used up. Write the plan now.'}
        elif name not in TOOL_NAMES:
            answer = {'error': f'Unknown tool {name!r}. Available: {", ".join(TOOL_NAMES)}.'}
        else:
            try:
                answer = getattr(self, name)(**(arguments or {}))
            except (TypeError, KeyError, ValueError) as error:
                answer = {'error': f'Bad arguments for {name}: {type(error).__name__}.'}
        self.calls.append({'tool': name, 'arguments': arguments, 'answer': answer})
        return answer

    # --- tools -------------------------------------------------------------------------------------------------------
    def _unknown(self, *activities):
        missing = [a for a in activities if not self.profile.has_activity(a)]
        return {'error': f'Unknown activity: {missing[0]!r}. Use list_activities.'} if missing else None

    def list_activities(self):
        p = self.profile
        rows = sorted(p.activity_cases.items(), key=lambda kv: (-kv[1], kv[0]))
        return {'total_cases': p.n_cases, 'activities': [
            {'activity': a, 'cases': n, 'cases_repeating': p.repeat_cases.get(a, 0)} for a, n in rows]}

    def next_steps(self, activity):
        if (error := self._unknown(activity)):
            return error
        found = [(b, info) for (a, b), info in self.profile.edges.items() if a == activity]
        found.sort(key=lambda kv: (-kv[1]['n_cases'], kv[0]))
        return {'activity': activity, 'cases_with_activity': self.profile.activity_cases[activity], 'successors': [
            {'activity': b, 'cases': i['n_cases'], 'median_gap_hours': _r(i['median_gap_hours']),
             'p90_gap_hours': _r(i['p90_gap_hours'])} for b, i in found[:MAX_LIST]]}

    def edge_stats(self, source, target):
        if (error := self._unknown(source, target)):
            return error
        info = self.profile.edge(source, target)
        if info is None:
            return {'source': source, 'target': target, 'cases': 0, 'note': 'This relation never occurs in the log.'}
        return {'source': source, 'target': target, 'cases': info['n_cases'], 'events': info['n_events'],
                'share_of_cases_with_source': _r(info['n_cases'] / self.profile.activity_cases[source], 3),
                'median_gap_hours': _r(info['median_gap_hours']), 'p90_gap_hours': _r(info['p90_gap_hours']),
                'enough_for_observed_timing': info['n_cases'] >= self.profile.n_min}

    def bypass_stats(self, activity):
        if (error := self._unknown(activity)):
            return error
        pair, around = self.profile.neighbours(activity)
        if pair is None:
            return {'activity': activity, 'note': 'Never between two other steps; removing it changes the start or end.'}
        direct = self.profile.edge(*pair)
        return {'activity': activity, 'most_frequent_predecessor': pair[0], 'most_frequent_successor': pair[1],
                'cases_with_that_neighbourhood': around, 'cases_going_directly': direct['n_cases'] if direct else 0,
                'direct_median_gap_hours': _r(direct['median_gap_hours']) if direct else None,
                'enough_for_observed_timing': bool(direct and direct['n_cases'] >= self.profile.n_min)}

    def loop_stats(self, activity):
        if (error := self._unknown(activity)):
            return error
        days = self.loop_days.get(activity, np.array([]))
        return {'activity': activity, 'cases_repeating': int(len(days)),
                'share_of_all_cases': _r(len(days) / self.profile.n_cases, 3),
                'median_days_first_to_last': _r(np.median(days)) if len(days) else None,
                'enough_for_cut_loop': len(days) >= self.profile.n_min}

    def variant_lookup(self, contains=None, excludes=None):
        if (error := self._unknown(*(contains or []), *(excludes or []))):
            return error
        cases = self.profile.cases
        mask = self.profile.selector_mask({'contains': contains or [], 'excludes': excludes or []})
        part = cases.loc[mask].assign(days=self.durations_days.reindex(cases.index[mask]).to_numpy())
        grouped = part.groupby('sequence').days.agg(['size', 'median']).sort_values('size', ascending=False)
        return {'matching_cases': int(mask.sum()), 'paths': [
            {'path': list(seq), 'cases': int(row['size']), 'median_days': _r(row['median'])}
            for seq, row in grouped.head(MAX_LIST).iterrows()]}

    def path_cases(self, from_activity, to_path):
        if (error := self._unknown(from_activity, *to_path)):
            return error
        n = self.profile.path_cases(from_activity, to_path)
        return {'from_activity': from_activity, 'to_path': list(to_path), 'cases': n,
                'enough_for_reroute': n >= self.profile.n_min}

    def count_cases(self, selector):
        selector = {k: v for k, v in (selector or {}).items() if v not in (None, [])}
        if (error := self._unknown(*selector.get('contains', []), *selector.get('excludes', []))):
            return error
        unknown = [c['name'] for c in selector.get('attribute_filters', []) if c['name'] not in self.profile.attributes]
        if unknown:
            return {'error': f'Unknown attribute {unknown[0]!r}. Available: {list(self.profile.attributes)}.'}
        if selector.get('ml_flagged') and not self.profile.has_ml_flags:
            return {'error': 'No ML flags are available in this session.'}
        mask = self.profile.selector_mask(selector)
        days = self.durations_days.reindex(self.profile.cases.index[mask])
        return {'cases': int(mask.sum()), 'share_of_all_cases': _r(mask.mean(), 3),
                'median_days': _r(days.median()) if len(days) else None,
                'enough_cases': int(mask.sum()) >= self.profile.n_min}

    def attribute_summary(self, name):
        if name not in self.profile.attributes:
            return {'error': f'Unknown attribute {name!r}. Available: {list(self.profile.attributes)}.'}
        values = pd.to_numeric(self.profile.cases[name], errors='coerce').dropna()
        if values.empty:
            return {'name': name, 'cases': 0}
        q = values.quantile([.1, .25, .5, .75, .9])
        return {'name': name, 'cases': int(len(values)), 'min': _r(values.min()), 'p10': _r(q[.1]), 'p25': _r(q[.25]),
                'median': _r(q[.5]), 'p75': _r(q[.75]), 'p90': _r(q[.9]), 'max': _r(values.max())}

    def ml_flag_stats(self):
        if not self.profile.has_ml_flags:
            return {'available': False, 'note': 'No out-of-fold ML flags were provided.'}
        flagged = self.profile.cases.ml_flag.astype(bool)
        days = self.durations_days.reindex(self.profile.cases.index)
        return {'available': True, 'flagged_cases': int(flagged.sum()), 'share': _r(flagged.mean(), 3),
                'median_days_flagged': _r(days[flagged.to_numpy()].median()),
                'median_days_not_flagged': _r(days[~flagged.to_numpy()].median())}
