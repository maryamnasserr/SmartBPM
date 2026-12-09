"""Plain-language views and reviewer edits for the two-stage page (no Streamlit here, so it is unit-tested).

    plain_step / selector_text / path_text    a plan in words a process owner can check
    assumption_rows                           every number that is not from the data, with its tested range
    issue_lines                               validator errors and warnings in words
    result_rows / result_summary              simulation results per tested value (preview or evaluation)
    human_edit / parse_values                 a reviewer's edit -> the next plan version (created_by human_edit)
"""
import copy
import math

from smartbpm.pathway.validator import MAGNITUDE_FIELDS

DECISION_LABELS = {'accept': 'Accept', 'accept_with_caution': 'Accept with caution', 'reject': 'Reject',
                   'modify': 'Modify the plan'}
STATUS_LABELS = {'new': 'New idea', 'compile_failed': 'Planning failed', 'plan_review': 'Plan review',
                 'locked': 'Locked, not yet evaluated', 'evaluated': 'Evaluated, decision pending',
                 'accept': 'Accepted', 'accept_with_caution': 'Accepted with caution', 'rejected': 'Rejected'}
CLASS_LABELS = {'applicable': 'Simulable from data', 'applicable_with_assumptions': 'Simulable with assumptions',
                'partly_executable': 'Partly simulable', 'not_simulable': 'Not simulable with this log',
                'no_change': 'No change proposed', 'invalid': 'Has errors'}


def _same(x):
    return x


def path_text(path, label=_same):
    return ' → '.join(label(a) for a in path) if path else '—'


def _hours(value):
    if value is None:
        return '—'
    value = float(value)
    if value >= 48:
        return f'{value / 24:g} days'
    return f'{value:g} h'


def plain_step(step, label=_same):
    """One step of a plan as a sentence."""
    op = step['op']
    if op == 'REMOVE':
        timing = ('the new waiting time comes from real declarations that skip it' if step['timing_source'] == 'observed'
                  else f'assumed new waiting time {_hours(step.get("value_hours"))}')
        return f'Remove “{label(step["activity"])}” ({timing}).'
    if op == 'INSERT':
        timing = (f'takes about {_hours(step.get("value_hours"))} (assumed)' if step['timing_source'] == 'assumed'
                  else 'duration taken from real declarations')
        return f'Add “{label(step["activity"])}” after “{label(step["after"])}”; it {timing}.'
    if op == 'SCALE_GAP':
        change = step['relative_change']
        word = 'shorter' if change < 0 else 'longer'
        return (f'Waiting between “{label(step["source"])}” and “{label(step["target"])}” becomes '
                f'{abs(change):.0%} {word}.')
    if op == 'CUT_LOOP':
        return (f'For {step["share"]:.0%} of the declarations that repeat “{label(step["activity"])}”, '
                'the repeat loop disappears.')
    if op == 'PARALLEL':
        return f'“{label(step["first"])}” and “{label(step["second"])}” happen at the same time.'
    if op == 'REORDER':
        return f'“{label(step["second"])}” happens before “{label(step["first"])}”.'
    if op == 'REROUTE':
        return (f'From “{label(step["from_activity"])}” on, declarations follow the real path '
                f'{path_text(step["to_path"], label)}.')
    if op == 'PROB':
        change = step['relative_change']
        word = 'more' if change > 0 else 'fewer'
        return (f'{abs(change):.0%} {word} declarations go from “{label(step["source"])}” directly to '
                f'“{label(step["target"])}”.')
    return op


def selector_text(selector, label=_same, selected_cases=None):
    """Which declarations the plan applies to, in words."""
    parts = []
    if selector.get('contains'):
        parts.append('containing ' + ', '.join(f'“{label(a)}”' for a in selector['contains']))
    if selector.get('excludes'):
        parts.append('without ' + ', '.join(f'“{label(a)}”' for a in selector['excludes']))
    for f in selector.get('attribute_filters') or []:
        parts.append(f'{f["name"]} {f["op"]} {f["value"]:g}' if isinstance(f['value'], (int, float))
                     else f'{f["name"]} {f["op"]} {f["value"]}')
    if selector.get('ml_flagged'):
        parts.append('flagged as likely slow by the early-warning model')
    text = 'Declarations ' + ' and '.join(parts) if parts else 'All declarations'
    share = selector.get('adoption_share', 1)
    if share < 1:
        text += f'; {share:.0%} of them adopt the change'
    if selected_cases is not None:
        text += f' ({selected_cases:,} in the earlier period)'
    return text + '.'


def assumption_rows(plan):
    """Every planner/reviewer number that is not from the data, with its tested range and reason."""
    rows = []
    for i, step in enumerate(plan['steps'], start=1):
        field = MAGNITUDE_FIELDS.get(step['op'])
        if field and (step.get('sweep_values') or step.get('reason')):
            rows.append({'Step': i, 'What': field.replace('_', ' '), 'Value': step[field],
                         'Tested values': ', '.join(f'{v:g}' for v in step.get('sweep_values') or []),
                         'Why it is assumed': step.get('reason') or ''})
        if step.get('timing_source') == 'assumed':
            rows.append({'Step': i, 'What': 'duration (hours)', 'Value': step.get('value_hours'),
                         'Tested values': ', '.join(f'{v:g}' for v in step.get('sweep_hours') or []),
                         'Why it is assumed': step.get('reason') or ''})
    return rows


def issue_lines(report):
    """(errors, warnings) of a validator report as short sentences."""
    def line(issue):
        where = f'step {issue["step"] + 1}: ' if issue.get('step') is not None else ''
        detail = f' ({issue["detail"]})' if issue.get('detail') else ''
        return f'{where}{issue["message"]}{detail}'
    return [line(e) for e in report.get('errors', [])], [line(w) for w in report.get('warnings', [])]


def _row(rows, metric):
    return next((r for r in rows if r['metric'] == metric), None)


def _ci(row, scale=1.0):
    if not row or not row.get('ci95'):
        return ''
    lo, hi = row['ci95']
    return f' [{lo * scale:+.2f}, {hi * scale:+.2f}]'


def result_rows(result):
    """One row per tested value of a `run_plan` result."""
    rows = []
    for point in result.get('points', []):
        cycle = _row(point['rows'], 'cycle_time_mean_days')
        long_ = _row(point['rows'], 'share_long_running')
        rework = _row(point['rows'], 'rework_rate')
        verdict = point.get('verdict') or {}
        rows.append({
            'Tested value': point['label'],
            'Declarations changed': point['affected_cases'],
            'Mean days (before → after)': (f'{cycle["baseline"]:.2f} → {cycle["improved"]:.2f}' if cycle else ''),
            'Change in days [95% range]': (f'{cycle["difference"]:+.2f}{_ci(cycle)}' if cycle else ''),
            'Long-running change (pp)': (f'{100 * long_["difference"]:+.1f}{_ci(long_, 100)}' if long_ else ''),
            'Rework change (pp)': (f'{100 * rework["difference"]:+.1f}' if rework else ''),
            'Added steps per changed declaration': point.get('added_steps_per_affected_case', 0),
            'Verdict': verdict.get('label', 'no verdict (no bootstrap)'),
            'Caution': verdict.get('caution', ''),
        })
    return rows


def result_summary(result):
    """One sentence about the whole tested range (for the decision step)."""
    points = result.get('points', [])
    if not points:
        return 'No simulation result.'
    codes = [((p.get('verdict') or {}).get('code')) for p in points]
    supported = sum(c == 'supported' for c in codes)
    period = 'later (evaluation)' if result.get('mode') == 'evaluation' else 'earlier (preview)'
    return (f'{period} period, {result.get("n_cases", 0):,} declarations: supported at {supported} of '
            f'{len(points)} tested values.')


def parse_values(text):
    """'0.25, 0.5; 0.75' -> [0.25, 0.5, 0.75]. Raises ValueError for anything that is not a finite number."""
    values = []
    for part in str(text).replace(';', ',').split(','):
        part = part.strip()
        if part:
            value = float(part)
            if not math.isfinite(value):
                raise ValueError('not a finite number')
            values.append(value)
    return values


def human_edit(plan, *, adoption_share=None, removed_steps=(), values=None, sweeps=None, note=''):
    """The next plan version after a reviewer's edit. `values`/`sweeps` map step index -> number / list for the
    step's assumed duration (value_hours / sweep_hours) or chosen size (share / relative_change + sweep_values)."""
    new = copy.deepcopy(plan)
    new['plan_version'] = plan['plan_version'] + 1
    new['parent_version'] = plan['plan_version']
    new['created_by'] = 'human_edit'
    if adoption_share is not None:
        new['case_selector']['adoption_share'] = float(adoption_share)
    steps = []
    for i, step in enumerate(new['steps']):
        if i in set(removed_steps):
            continue
        field = MAGNITUDE_FIELDS.get(step['op'])
        if values and i in values:
            if field:
                step[field] = float(values[i])
            elif step.get('timing_source') == 'assumed':
                step['value_hours'] = float(values[i])
        if sweeps and i in sweeps:
            if field:
                step['sweep_values'] = [float(v) for v in sweeps[i]]
            elif step.get('timing_source') == 'assumed':
                step['sweep_hours'] = [float(v) for v in sweeps[i]]
        steps.append(step)
    new['steps'] = steps
    if removed_steps:
        new['fidelity_note'] = (new.get('fidelity_note', '') + f' Reviewer removed step(s) '
                                f'{", ".join(str(i + 1) for i in sorted(removed_steps))}.').strip()
    if note:
        new['fidelity_note'] = (new.get('fidelity_note', '') + ' Reviewer note: ' + note.strip()).strip()
    if not steps and new['applicability'] not in ('not_simulable', 'no_change'):
        new['applicability'] = 'not_simulable' if new['not_simulable_parts'] else 'no_change'
    return new
