"""Exploratory evaluation experiments on top of the paired trace replay (never the primary result).

- `sensitivity_sweep`: the same intervention at other magnitudes (O1 gap reduction r; O2 share s, i.e. sensitivity
  to the recommendation's proposed magnitude) and, for O2, other case-draw seeds.
- `compare_levers`: baseline vs O2-only vs O1-only vs combined on the same cohort; additivity and overlap.
- `rank_levers`: a table of measured, reproducible quantities per lever; the ordering rule is explicit.
- `later_period_check`: refuses (status `not_meaningful`) when the recommendations' evidence covers the evaluation
  period, which is the case for every stored recommendation (scope `full_log`).

Every function is pure (no Streamlit, no repository) and deterministic for fixed seeds.
"""
from dataclasses import dataclass

from smartbpm.simulation import replay_evaluation as ev
from smartbpm.simulation.change_operators import RemoveRework, ScaleGap
from smartbpm.simulation.replay_parameters import (BOOTSTRAP_SEED, SWEEP_O1_CHANGES, SWEEP_O2_SEEDS, SWEEP_O2_SHARES,
                                                  SWEEP_REPLICATIONS)

EXPERIMENTS_VERSION = 'replay-experiments-1.0'
APPROVED = 'approved (production store)'
EXPLORATORY_PENDING = 'pending review (exploratory)'
RANKING_RULE = ('Ordered by the cohort-average reduction of mean completion time (largest first); ties by the mean '
                'days saved per changed case, then by lever name. No composite score; every input is a column.')


@dataclass(frozen=True)
class Lever:
    """One distinct intervention (operator + parameters) with the recommendations that propose it."""
    intervention: ev.Intervention
    evidence_status: str
    recommendation_ids: tuple
    store: str = ''

    @property
    def name(self):
        op = self.intervention.operator
        if isinstance(op, ScaleGap):
            return f'O1 {op.source} → {op.target} ({op.relative_change:+.0%})'
        return f'O2 {op.target} (share {op.share:.0%})'

    @property
    def primary(self):
        return self.evidence_status == APPROVED


def with_magnitude(intervention, value, seed=None):
    """The same intervention with another magnitude (O1: r; O2: share s) and, for O2, optionally another seed."""
    op = intervention.operator
    if isinstance(op, ScaleGap):
        new = ScaleGap(op.source, op.target, value)
    else:
        new = RemoveRework(op.target, value, op.seed if seed is None else seed)
    return ev.Intervention(intervention.recommendation_id, intervention.scenario, new, intervention.title,
                           intervention.provenance)


def _magnitude(intervention):
    op = intervention.operator
    return op.relative_change if isinstance(op, ScaleGap) else op.share


def _summary(magnitude, seed, evaluated, recommended):
    effect, verdict = evaluated['effect'], evaluated['verdict'] or {}
    row = {r['metric']: r for r in evaluated['rows']}['cycle_time_mean_days']
    return {'magnitude': magnitude, 'seed': seed, 'recommended': recommended,
            'affected_cases': effect['affected_cases'],
            'delta_mean_days': effect['delta_cycle_time_mean_days'], 'ci95_days': row['ci95'],
            'mean_days_saved_per_affected_case': effect['mean_days_saved_per_affected_case'],
            'delta_share_long_running': effect['delta_share_long_running'],
            'verdict': verdict.get('code'), 'verdict_label': verdict.get('label')}


def stability(rows):
    """Is the conclusion the same across all settings? Plain statement plus the counts behind it."""
    codes = [r['verdict'] for r in rows]
    recommended = next((r for r in rows if r['recommended']), rows[0])
    same = sum(c == recommended['verdict'] for c in codes)
    signs = {(-1 if r['delta_mean_days'] < 0 else 1 if r['delta_mean_days'] > 0 else 0) for r in rows}
    stable = same == len(rows)
    by_code = {}
    for r in rows:
        by_code.setdefault(r['verdict'], []).append(r['magnitude'])
    detail = '; '.join(f"{code}: {sorted(set(m))}" for code, m in sorted(by_code.items()))
    statement = (f"Stable: the provisional verdict is “{recommended['verdict']}” in all {len(rows)} settings."
                 if stable else
                 f"Depends on the settings: the verdict matches the recommended setting in {same} of {len(rows)} "
                 f"settings ({detail}).")
    statement += (' The completion-time effect never increases completion time.' if signs <= {-1, 0}
                  else ' In some settings completion time increases.')
    return {'stable': stable, 'settings': len(rows), 'same_verdict_as_recommended': same, 'verdicts': by_code,
            'effect_never_positive': signs <= {-1, 0}, 'statement': statement}


def sensitivity_sweep(cohort, intervention, magnitudes=None, seeds=None, *, replications=SWEEP_REPLICATIONS,
                      bootstrap_seed=BOOTSTRAP_SEED, thresholds=None):
    """Effect and provisional verdict of one intervention at other magnitudes (and O2 seeds). Exploratory."""
    o2 = isinstance(intervention.operator, RemoveRework)
    recommended = _magnitude(intervention)
    magnitudes = tuple(magnitudes or (SWEEP_O2_SHARES if o2 else SWEEP_O1_CHANGES))
    magnitudes = tuple(sorted(set(magnitudes) | {recommended}, key=abs))
    seeds = tuple(seeds or SWEEP_O2_SEEDS) if o2 else (None,)
    rows = []
    for seed in seeds:
        for value in magnitudes:
            item = with_magnitude(intervention, value, seed)
            evaluated = ev.evaluate_arms(cohort, [item], replications=replications, seed=bootstrap_seed,
                                         thresholds=thresholds)
            is_recommended = value == recommended and (seed is None or seed == intervention.operator.seed)
            rows.append(_summary(value, seed, evaluated, is_recommended))
    return {'experiment': 'sensitivity', 'exploratory': True, 'version': EXPERIMENTS_VERSION,
            'intervention': intervention.describe(), 'operator': 'O2' if o2 else 'O1',
            'axis': ("sensitivity to the recommendation's proposed magnitude (share of eligible cases changed)" if o2
                     else 'gap reduction on the targeted step pair (relative change r)'),
            'recommended_magnitude': recommended, 'magnitudes': list(magnitudes),
            'seeds': [s for s in seeds if s is not None], 'replications': replications,
            'bootstrap_seed': bootstrap_seed, 'rows': rows, 'stability': stability(rows)}


def compare_levers(cohort, o2_levers, o1_levers, *, replications=SWEEP_REPLICATIONS, bootstrap_seed=BOOTSTRAP_SEED,
                   thresholds=None):
    """Baseline vs O2-only vs O1-only vs combined on the same cohort, with additivity and case overlap."""
    groups = {'O2 only': list(o2_levers), 'O1 only': list(o1_levers)}
    groups['Combined'] = groups['O2 only'] + groups['O1 only']
    if not groups['O2 only'] or not groups['O1 only']:
        missing = 'O1' if not groups['O1 only'] else 'O2'
        return {'experiment': 'lever_comparison', 'available': False, 'exploratory': True,
                'reason': f'No applicable {missing} lever, so a combined comparison is not possible.'}
    arms = {}
    for name, levers in groups.items():
        evaluated = ev.evaluate_arms(cohort, [lever.intervention for lever in levers], replications=replications,
                                     seed=bootstrap_seed, thresholds=thresholds)
        touched = set().union(*map(set, evaluated['affected'].values()))
        arms[name] = {'levers': [lever.name for lever in levers], 'evaluated': evaluated, 'touched': touched,
                      'summary': _summary(None, None, evaluated, True)}
    a, b, c = (arms[k]['summary']['delta_mean_days'] for k in ('O2 only', 'O1 only', 'Combined'))
    interaction = c - (a + b)
    overlap = arms['O2 only']['touched'] & arms['O1 only']['touched']
    tolerance = 1e-9
    if abs(interaction) <= tolerance:
        kind = 'additive'
        text = 'The combined effect equals the sum of the separate effects.'
    elif interaction > 0:
        kind = 'diminishing (sub-additive)'
        text = ('The combined effect is smaller than the sum of the separate effects: both changes act on some of '
                'the same recorded time.')
    else:
        kind = 'super-additive'
        text = 'The combined effect is larger than the sum of the separate effects.'
    exploratory = not all(lever.primary for lever in groups['Combined'])
    return {'experiment': 'lever_comparison', 'available': True, 'exploratory': exploratory,
            'version': EXPERIMENTS_VERSION, 'replications': replications, 'bootstrap_seed': bootstrap_seed,
            'composition_order': [lever.intervention.key for lever in groups['Combined']],
            'arms': {name: {'levers': arm['levers'], **arm['summary'],
                            'rows': arm['evaluated']['rows']} for name, arm in arms.items()},
            'additivity': {'kind': kind, 'interaction_days': interaction, 'sum_of_separate_days': a + b,
                           'combined_days': c, 'overlapping_cases': len(overlap),
                           'statement': f'{text} {len(overlap):,} declarations are changed by both levers.'},
            'evidence_status': sorted({lever.evidence_status for lever in groups['Combined']})}


def rank_levers(cohort, levers, sweeps=None, *, replications=SWEEP_REPLICATIONS, bootstrap_seed=BOOTSTRAP_SEED,
                thresholds=None):
    """Measured quantities per lever and an explicit ordering. Informative only with at least two levers."""
    sweeps = sweeps or {}
    rows = []
    for lever in levers:
        evaluated = ev.evaluate_arms(cohort, [lever.intervention], replications=replications, seed=bootstrap_seed,
                                     thresholds=thresholds)
        effect = evaluated['effect']
        mean = {r['metric']: r for r in evaluated['rows']}['cycle_time_mean_days']
        sweep = sweeps.get(lever.name)
        rows.append({'lever': lever.name, 'recommendation_ids': list(lever.recommendation_ids),
                     'evidence_status': lever.evidence_status, 'store': lever.store,
                     'affected_cases': effect['affected_cases'],
                     'reduction_days': -effect['delta_cycle_time_mean_days'],
                     'reduction_hours': -effect['delta_cycle_time_mean_days'] * 24,
                     'relative_reduction_percent': -mean['percent_change'] if mean['percent_change'] is not None
                     else None,
                     'mean_days_saved_per_affected_case': effect['mean_days_saved_per_affected_case'],
                     'ci95_days': mean['ci95'], 'verdict': (evaluated['verdict'] or {}).get('code'),
                     'stability': None if sweep is None else (
                         f"{sweep['stability']['same_verdict_as_recommended']}/{sweep['stability']['settings']} "
                         'settings with the same verdict')})
    rows.sort(key=lambda r: (-r['reduction_days'], -r['mean_days_saved_per_affected_case'], r['lever']))
    for rank, row in enumerate(rows, 1):
        row['rank'] = rank
    informative = len(rows) >= 2
    return {'experiment': 'lever_ranking', 'version': EXPERIMENTS_VERSION, 'rule': RANKING_RULE, 'rows': rows,
            'informative': informative,
            'exploratory': not all(lever.primary for lever in levers),
            'statement': (f'{len(rows)} levers ranked by the rule below.' if informative else
                          f'Not informative: only {len(rows)} lever is available, so there is nothing to rank.')}


def later_period_check(interventions, log_window, cutoff=None):
    """Refuse a later-period 'robustness' replay: the evidence of the recommendations overlaps any later period.

    `log_window` is the (first, last) event date of the verified log. Stored evidence scopes are `full_log` or `cases_containing:<activity>`; both span the whole log in time. No
    recommendation carries evidence from an earlier window only, so no clean split exists and no experiment is run.
    """
    scopes = {i.recommendation_id: (i.provenance or {}).get('evidence_scope') for i in interventions}
    whole_log = {rid for rid, scope in scopes.items()
                 if scope == 'full_log' or (isinstance(scope, str) and scope.startswith('cases_containing:'))}
    unknown = sorted(set(scopes) - whole_log)
    reason = ('Not meaningful: in-sample evidence. The recommendations were derived from evidence covering the whole '
              f'log ({log_window[0]} to {log_window[1]}), which includes every later-period case. Replaying a later '
              'period would test them on data they were built from, so it would not be an out-of-sample robustness '
              'check. No later-period experiment is run.')
    if unknown:
        reason += f' Evidence scope not recorded for {unknown}; separation cannot be established either.'
    if not interventions:
        reason = 'No intervention applied; nothing to check.'
    return {'experiment': 'later_period', 'status': 'not_meaningful', 'cutoff': cutoff, 'scopes': scopes,
            'log_window': list(log_window), 'reason': reason}


def robustness_suite(cohort, applied, levers, o1_names, log_window, *, o2_seeds=None,
                     replications=SWEEP_REPLICATIONS, thresholds=None):
    """All exploratory experiments for one primary configuration.

    `applied`: the interventions of the primary run; `levers`: every candidate `Lever`; `o1_names`: the O1 lever names
    to compare with the applied O2 change. Returns {'sensitivity', 'lever_comparison', 'ranking_primary',
    'ranking_all', 'later_period'}; each part is stored separately by the caller.
    """
    applied_names = set()
    sweeps = {}
    for item in applied:
        lever = Lever(item, APPROVED, (item.recommendation_id,))
        sweeps[lever.name] = sensitivity_sweep(cohort, item, seeds=o2_seeds, replications=replications,
                                               thresholds=thresholds)
        applied_names.add(lever.name)
    for lever in levers:
        if lever.name not in sweeps:   # ranking stability: the lever's own seed only
            own = (lever.intervention.operator.seed,) if isinstance(lever.intervention.operator, RemoveRework) else None
            sweeps[lever.name] = sensitivity_sweep(cohort, lever.intervention, seeds=own, replications=replications,
                                                   thresholds=thresholds)
    applied_levers = [lever for lever in levers if lever.name in applied_names] or \
        [Lever(item, APPROVED, (item.recommendation_id,)) for item in applied]
    o2 = [lever for lever in applied_levers if isinstance(lever.intervention.operator, RemoveRework)]
    o1 = [lever for lever in levers if lever.name in set(o1_names) and isinstance(lever.intervention.operator, ScaleGap)]
    primary_levers = [lever for lever in levers if lever.primary]
    return {
        'sensitivity': [sweeps[name] for name in sorted(applied_names)],
        'lever_comparison': compare_levers(cohort, o2, o1, replications=replications, thresholds=thresholds),
        'ranking_primary': rank_levers(cohort, primary_levers, sweeps, replications=replications,
                                       thresholds=thresholds),
        'ranking_all': rank_levers(cohort, levers, sweeps, replications=replications, thresholds=thresholds),
        'later_period': later_period_check(applied, log_window),
    }
