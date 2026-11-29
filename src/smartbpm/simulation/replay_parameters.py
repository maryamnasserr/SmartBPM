"""Single source of the PROVISIONAL parameters of the counterfactual trace replay (SIMULATION_PROTOCOL.md 1.0-draft).

Every module that uses one of these values imports it from here; change a value here only together with a new
protocol version and change-log entry. `metadata()` is stored with every saved comparison so a result always states
the values it was computed with. This module imports nothing from SmartBPM (no circular imports).
"""
PROTOCOL = 'docs/simulation/SIMULATION_PROTOCOL.md'
PROTOCOL_VERSION = '1.0-draft'
PENDING = 'PENDING SUPERVISOR CONFIRMATION'

MATERIALITY_CYCLE_TIME_DAYS = 0.5       # protocol §8: improvement of mean cycle time needed for "supported"
MATERIALITY_LONG_RUNNING_SHARE = 0.01   # protocol §8: 1.0 percentage point of share long-running
MIN_AFFECTED_CASES = 30                 # protocol §6 pool_too_small: fewer eligible/affected cases -> not simulated
SAMPLE_SEED = 51900                     # protocol §2: case-selection (sampling) seed
O2_SELECTION_SEED = 52001               # protocol §5: which eligible cases O2 changes (verdict seed)
O2_ROBUSTNESS_SEEDS = tuple(range(52002, 52011))   # protocol §5: reported only, never used for verdicts
BOOTSTRAP_SEED = 51001                  # protocol §7
BOOTSTRAP_REPLICATIONS = 1000           # protocol §7
# Exploratory sensitivity sweep (protocol §10 grid). Fewer bootstrap replications than the primary run, for speed.
SWEEP_O1_CHANGES = (-0.1, -0.2, -0.3, -0.4, -0.5)
SWEEP_O2_SHARES = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)
SWEEP_O2_SEEDS = (O2_SELECTION_SEED, 52002, 52003)
SWEEP_REPLICATIONS = 200

PARAMETERS = (
    {'name': 'materiality_cycle_time_days', 'value': MATERIALITY_CYCLE_TIME_DAYS, 'unit': 'days', 'status': PENDING,
     'protocol': '§8', 'effect': 'Verdict "supported" needs mean completion time to improve by at least this much '
                                 '(with its 95% range entirely below zero).'},
    {'name': 'materiality_long_running_share', 'value': MATERIALITY_LONG_RUNNING_SHARE, 'unit': 'share (0.01 = 1 pp)',
     'status': PENDING, 'protocol': '§8', 'effect': 'Same rule for the share of long-running cases.'},
    {'name': 'min_affected_cases', 'value': MIN_AFFECTED_CASES, 'unit': 'cases', 'status': 'provisional (draft protocol)',
     'protocol': '§6', 'effect': 'A recommendation whose eligible pool in the selected cases is smaller is not simulated '
                                 '(reason pool_too_small).'},
    {'name': 'o2_share', 'value': 'abs(relative_change) of the recommendation scenario', 'unit': 'share of eligible cases',
     'status': 'taken from the reviewed recommendation; bounded (0, 1] by O2 and [-0.5, 0) by the catalogue',
     'protocol': '§6', 'effect': 'Fraction of eligible cases whose loop O2 removes.'},
    {'name': 'sample_seed', 'value': SAMPLE_SEED, 'unit': 'seed', 'status': 'fixed (draft protocol)', 'protocol': '§2',
     'effect': 'Which cases a per-variant sample selects; no effect when all cases are used.'},
    {'name': 'o2_selection_seed', 'value': O2_SELECTION_SEED, 'unit': 'seed', 'status': 'fixed (draft protocol)',
     'protocol': '§5', 'effect': 'Which eligible cases O2 changes; seeds 52002-52010 are shown as robustness only.'},
    {'name': 'bootstrap_seed', 'value': BOOTSTRAP_SEED, 'unit': 'seed', 'status': 'fixed (draft protocol)',
     'protocol': '§7', 'effect': 'Resampled case indices for the 95% ranges.'},
    {'name': 'bootstrap_replications', 'value': BOOTSTRAP_REPLICATIONS, 'unit': 'replications',
     'status': 'default (draft protocol); adjustable on the page', 'protocol': '§7',
     'effect': 'Precision of the 95% ranges.'},
    {'name': 'sweep_grid', 'value': {'o1_relative_change': list(SWEEP_O1_CHANGES), 'o2_share': list(SWEEP_O2_SHARES),
                                     'o2_seeds': list(SWEEP_O2_SEEDS), 'replications': SWEEP_REPLICATIONS},
     'unit': 'grid', 'status': 'exploratory setting (protocol §10 grid)', 'protocol': '§10',
     'effect': 'Settings of the exploratory sensitivity sweep; never used for the primary verdict.'},
)


def metadata():
    """Parameter table (plain JSON) recorded with every saved result."""
    return {'protocol': PROTOCOL, 'protocol_version': PROTOCOL_VERSION,
            'parameters': [dict(p, value=list(p['value']) if isinstance(p['value'], tuple) else p['value'])
                           for p in PARAMETERS]}
