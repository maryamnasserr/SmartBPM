"""What the event log contains, in the form the PCP validator (and later the LLM-B data tools) need.

Built from a replay trace table (columns of `simulation.replay_cohort.TRACE_COLUMNS`; only case_id, pos, activity,
gap_hours, path_group and variant_id are used). Build it from the EARLIER / training part of the log only, never from
the locked ML test partition or the later evaluation period. Optional case attributes (e.g. amount) and an optional
set of ML-flagged case ids (out-of-fold predictions only) can be attached for case selectors.
"""
from dataclasses import dataclass, field
import operator

import pandas as pd

DEFAULT_N_MIN = 30
_OPS = {'<': operator.lt, '<=': operator.le, '>': operator.gt, '>=': operator.ge, '==': operator.eq,
        '!=': operator.ne}


@dataclass
class LogProfile:
    cases: pd.DataFrame                     # index case_id; columns sequence (tuple), path_group, variant_id, ml_flag, attrs
    activity_cases: dict                    # activity -> number of cases containing it
    repeat_cases: dict                      # activity -> number of cases containing it at least twice
    edges: dict                             # (a, b) -> {'n_cases', 'n_events', 'median_gap_hours', 'p90_gap_hours'}
    attributes: tuple = field(default=())
    has_ml_flags: bool = False
    n_min: int = DEFAULT_N_MIN

    # --- construction ---------------------------------------------------------------------------------------------
    @classmethod
    def from_traces(cls, traces, case_attributes=None, ml_flagged=None, n_min=DEFAULT_N_MIN):
        ordered = traces.sort_values(['case_id', 'pos'], kind='stable')
        grouped = ordered.groupby('case_id', sort=True)
        cases = pd.DataFrame({'sequence': grouped.activity.agg(tuple)})
        for column in ('path_group', 'variant_id'):
            cases[column] = grouped[column].first().astype(str) if column in ordered else ''
        cases['ml_flag'] = cases.index.isin(set(map(str, ml_flagged))) if ml_flagged is not None else False
        attributes = ()
        if case_attributes is not None:
            attrs = case_attributes.copy()
            attrs.index = attrs.index.astype(str)
            cases.index = cases.index.astype(str)
            attributes = tuple(c for c in attrs.columns if c not in cases.columns)
            cases = cases.join(attrs[list(attributes)], how='left')
        counts = ordered.groupby(['case_id', 'activity'], sort=False).size()
        activity_cases = counts.groupby(level='activity').size().astype(int).to_dict()
        repeat_cases = counts[counts > 1].groupby(level='activity').size().astype(int).to_dict()
        previous = ordered.groupby('case_id', sort=False).activity.shift()
        pairs = ordered.assign(source=previous).dropna(subset=['source'])
        edges = {}
        for (a, b), part in pairs.groupby(['source', 'activity'], sort=True):
            gaps = part.gap_hours.dropna()
            edges[(a, b)] = {'n_cases': int(part.case_id.nunique()), 'n_events': int(len(part)),
                             'median_gap_hours': float(gaps.median()) if len(gaps) else None,
                             'p90_gap_hours': float(gaps.quantile(.9)) if len(gaps) else None}
        return cls(cases=cases, activity_cases=activity_cases, repeat_cases=repeat_cases, edges=edges,
                   attributes=attributes, has_ml_flags=ml_flagged is not None, n_min=n_min)

    # --- questions --------------------------------------------------------------------------------------------------
    @property
    def n_cases(self):
        return len(self.cases)

    def has_activity(self, activity):
        return activity in self.activity_cases

    def edge(self, source, target):
        return self.edges.get((source, target))

    def edge_cases(self, source, target):
        info = self.edge(source, target)
        return info['n_cases'] if info else 0

    def neighbours(self, activity):
        """Most frequent (predecessor, successor) pair around `activity` and in how many cases it occurs."""
        counts = {}
        for sequence in self.cases.sequence:
            for i, act in enumerate(sequence):
                if act == activity and 0 < i < len(sequence) - 1:
                    pair = (sequence[i - 1], sequence[i + 1])
                    counts[pair] = counts.get(pair, 0) + 1
                    break
        if not counts:
            return None, 0
        pair = max(sorted(counts), key=counts.get)
        return pair, counts[pair]

    def bypass_cases(self, activity):
        """Cases that go directly predecessor->successor of the most frequent neighbourhood of `activity`
        (the empirical gap pool for REMOVE with observed timing)."""
        pair, _ = self.neighbours(activity)
        return (pair, self.edge_cases(*pair)) if pair else (None, 0)

    def path_cases(self, from_activity, to_path):
        """Cases whose remaining path, from the first occurrence of from_activity, equals to_path exactly."""
        to_path = tuple(to_path)
        count = 0
        for sequence in self.cases.sequence:
            if from_activity in sequence and sequence[sequence.index(from_activity):] == to_path:
                count += 1
        return count

    def selector_mask(self, selector):
        cases = self.cases
        mask = pd.Series(True, index=cases.index)
        for activity in selector.get('contains', ()):
            mask &= cases.sequence.map(lambda s, a=activity: a in s)
        for activity in selector.get('excludes', ()):
            mask &= ~cases.sequence.map(lambda s, a=activity: a in s)
        if selector.get('path_groups'):
            mask &= cases.path_group.isin(selector['path_groups'])
        if selector.get('variant_ids'):
            mask &= cases.variant_id.isin(selector['variant_ids'])
        for condition in selector.get('attribute_filters', ()):
            name = condition['name']
            if name not in self.attributes:
                continue                      # reported by the validator; ignored for counting
            values = cases[name]
            try:
                mask &= _OPS[condition['op']](values, condition['value']).fillna(False).astype(bool)
            except TypeError:
                mask &= False
        if selector.get('ml_flagged'):
            mask &= cases.ml_flag.astype(bool)
        return mask

    def count_cases(self, selector):
        """Cases the selector hits BEFORE the adoption share is applied."""
        return int(self.selector_mask(selector).sum())
