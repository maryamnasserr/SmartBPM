"""Compare independently recalculated source metrics with dashboard payloads."""
from pathlib import Path
import sys
import json
import xml.etree.ElementTree as ET
from collections import Counter
import pandas as pd
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from smartbpm.dashboard import load_dashboard_events, prepare_dashboard, C


def audit():
    records = []
    for _, trace in ET.iterparse(ROOT / 'data/raw/DomesticDeclarations.xes', events=['end']):
        if trace.tag.rsplit('}', 1)[-1] != 'trace':
            continue
        case = next(x.get('value') for x in trace if x.get('key') == 'concept:name')
        for event in trace:
            if event.tag.rsplit('}', 1)[-1] == 'event':
                attrs = {x.get('key'): x.get('value') for x in event}
                records.append((case, attrs['concept:name'], pd.Timestamp(attrs['time:timestamp']).tz_convert('UTC'), attrs.get('org:resource')))
        trace.clear()
    raw = pd.DataFrame(records, columns=[C.case,C.activity,C.timestamp,C.resource])
    raw['_source_order'] = range(len(raw))
    raw = raw.sort_values([C.case,C.timestamp,'_source_order'], kind='stable')
    events = load_dashboard_events(ROOT / 'data/processed/domestic_declarations_cleaned.parquet')
    summary, tables = prepare_dashboard(events)
    sequences = raw.groupby(C.case)[C.activity].agg(tuple)
    times = raw.groupby(C.case)[C.timestamp].agg(['min','max'])
    days = (times['max']-times['min']).dt.total_seconds()/86400
    checks = []
    def check(name, definition, expected, actual):
        same = abs(expected-actual)<1e-10 if isinstance(expected,float) else expected==actual
        checks.append(dict(metric=name,definition=definition,source='Raw XES XML, UTC; all recorded events retained',independent=expected,frontend_payload=actual,status='PASS' if same else 'FAIL'))
    check('Cases','Distinct case IDs',raw[C.case].nunique(),summary['total_cases'])
    check('Events','Recorded event occurrences',len(raw),summary['total_events'])
    check('Activities','Distinct recorded activity labels',raw[C.activity].nunique(),summary['total_activities'])
    check('Resources','Distinct nonmissing resource categories',raw[C.resource].nunique(),events[C.resource].nunique())
    check('Paths','Distinct timestamp/source-ordered activity sequences',len(Counter(sequences)),summary['variant_count'])
    check('Repeating cases','Cases with any activity occurring more than once',sum(len(s)!=len(set(s)) for s in sequences),summary['cases_with_repeated_activities'])
    for key, value in days.describe(percentiles=[.05,.25,.5,.75,.9,.95,.99]).items():
        check('Duration '+key,'Case-level last minus first recorded UTC timestamp, days; pandas linear quantiles',float(value),summary['duration_days'][key])
    check('Activity frequencies','Event occurrences per activity',raw[C.activity].value_counts().to_dict(),summary['activity_frequency'])
    check('Resource frequencies','Event occurrences per resource category',raw[C.resource].value_counts().to_dict(),dict(zip(tables['resource_frequency'].resource,tables['resource_frequency'].event_count)))
    check('Variant coverage','Sum of case counts over all exact paths',len(sequences),int(tables['process_variants'].case_count.sum()))
    out=ROOT/'outputs/reports/redesign_metric_verification.json'
    out.write_text(json.dumps(checks,indent=2,default=int),encoding='utf-8')
    print(f'{len(checks)} metric checks; '+str(Counter(c['status'] for c in checks)))
    assert all(c['status']=='PASS' for c in checks)

if __name__=='__main__': audit()
