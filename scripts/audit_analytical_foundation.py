"""Independent raw-XES analytical checks; no hardcoded dataset totals.

Expected values use XML, Counter and direct per-case arithmetic. Actual values
come from the same backend functions that feed Streamlit; no source is rewritten.
"""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
import numpy as np
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from smartbpm.dashboard import C,load_dashboard_events,prepare_dashboard,filter_cases
from smartbpm.process_mining import discover_transitions,repetition_performance
from smartbpm.performance import investigate
from smartbpm.recommendation_evidence import retrieve,validate_package
from smartbpm.recommendation_llm import messages_for
from smartbpm.simulation.workflow import load_bundle


def read_xml(path):
    rows=[];trace_count=empty_traces=0
    def attrs(element):
        result={}
        for child in element:
            kind=child.tag.rsplit('}',1)[-1]
            if kind=='event':continue
            name,value=child.get('key'),child.get('value')
            if not name:continue
            if kind=='date':
                value=pd.Timestamp(value)
                if value.tzinfo is None:raise ValueError('Ambiguous source timezone')
                value=value.tz_convert('UTC')
            elif kind=='float':value=float(value)
            elif kind=='int':value=int(value)
            elif kind=='boolean':value=value=='true'
            result[name]=value
        return result
    for _,trace in ET.iterparse(path,events=['end']):
        if trace.tag.rsplit('}',1)[-1]!='trace':continue
        trace_count+=1
        case_attrs={'case:'+key:value for key,value in attrs(trace).items()}
        count=0
        for event in trace:
            if event.tag.rsplit('}',1)[-1]=='event':
                rows.append({**attrs(event),**case_attrs})
                count+=1
        empty_traces+=count==0
        trace.clear()
    return pd.DataFrame(rows),trace_count,empty_traces


def audit():
    raw_path=ROOT/'data/raw/DomesticDeclarations.xes'
    raw,traces,empty=read_xml(raw_path)
    events=load_dashboard_events(ROOT/'data/processed/domestic_declarations_cleaned.parquet')
    checks=[]
    def checked(name,action):
        action()
        checks.append({'check':name,'status':'PASS'})
    def equal(actual,expected):
        if actual!=expected:raise AssertionError((actual,expected))
    restored=events.sort_values('_source_order').reset_index(drop=True)
    checked('All original event/trace attributes and rows preserved',lambda:pd.testing.assert_frame_equal(raw[restored.drop(columns='_source_order').columns],restored.drop(columns='_source_order'),check_dtype=False,check_exact=True))
    raw['_source_order']=np.arange(len(raw))
    raw=raw.sort_values([C.case,C.timestamp,'_source_order'],kind='stable').reset_index(drop=True)
    summary,tables=prepare_dashboard(events)
    groups=list(raw.groupby(C.case,sort=True))
    expected_cases={case:{'event_count':len(g),'elapsed_days':(g[C.timestamp].iloc[-1]-g[C.timestamp].iloc[0]).total_seconds()/86400,'start_activity':g[C.activity].iloc[0],'end_activity':g[C.activity].iloc[-1],'start_timestamp':g[C.timestamp].iloc[0],'end_timestamp':g[C.timestamp].iloc[-1]} for case,g in groups}
    expected=pd.DataFrame.from_dict(expected_cases,orient='index').rename_axis(C.case).sort_index()
    checked('Every case count, span and endpoint',lambda:pd.testing.assert_frame_equal(tables['case_summary'].set_index(C.case)[expected.columns].sort_index(),expected,check_dtype=False))
    sequences={case:tuple(g[C.activity]) for case,g in groups}
    variants=Counter(sequences.values())
    actual_variants={tuple(json.loads(r.sequence)):int(r.case_count) for r in tables['process_variants'].itertuples()}
    checked('All exact process paths and frequencies',lambda:equal(actual_variants,dict(variants)))
    checked('All variant shares use case denominator',lambda:np.testing.assert_allclose(tables['process_variants'].case_share,tables['process_variants'].case_count/len(groups),atol=1e-15))
    gaps=defaultdict(list);pair_cases=defaultdict(set)
    for case,g in groups:
        values=list(zip(g[C.activity],g[C.timestamp]))
        for (a,t1),(b,t2) in zip(values,values[1:]):
            gaps[a,b].append((t2-t1).total_seconds()/3600)
            pair_cases[a,b].add(case)
    transitions,mining=discover_transitions(events)
    for row in transitions.itertuples():
        values=gaps[row.source,row.target]
        np.testing.assert_allclose([row.frequency,row.case_count,row.mean_hours,row.median_hours,row.p90_hours,row.p95_hours,row.max_hours,row.zero_gap_occurrences],
            [len(values),len(pair_cases[row.source,row.target]),np.mean(values),np.median(values),np.quantile(values,.9),np.quantile(values,.95),max(values),sum(v==0 for v in values)],atol=1e-10,rtol=1e-12)
    checked('Every transition frequency, unique-case denominator and gap statistic',lambda:equal(len(transitions),len(gaps)))
    checked('Consecutive transition conservation',lambda:equal(mining['transition_occurrences'],sum(len(v) for v in gaps.values())))
    stats,views=investigate(events,tables)
    spans=expected.elapsed_days.to_numpy()
    checked('Performance mean, median and upper percentiles',lambda:np.testing.assert_allclose([stats['mean_days'],stats['median_days'],stats['p75_days'],stats['p90_days'],stats['p95_days']],[np.mean(spans),np.median(spans),*np.quantile(spans,[.75,.9,.95])],atol=1e-12))
    repeated={case:any(n>1 for n in Counter(seq).values()) for case,seq in sequences.items()}
    checked('Repeated-activity case population',lambda:equal(summary['cases_with_repeated_activities'],sum(repeated.values())))
    _,repeated_groups=repetition_performance(tables['case_summary'],tables['repeated_activities_by_case'])
    for label,mask in [('Repeated activity',True),('No repeated activity',False)]:
        values=expected.loc[[case for case in expected.index if repeated[case]==mask],'elapsed_days']
        row=repeated_groups.loc[repeated_groups.group.eq(label)].iloc[0]
        np.testing.assert_allclose([row.cases,row.mean_days,row.median_days,row.p90_days],[len(values),values.mean(),values.median(),values.quantile(.9)],atol=1e-12)
    checks.append({'check':'Repetition comparison case denominators and spans','status':'PASS'})
    counts=raw[C.activity].value_counts()
    chosen=counts.index[-1]
    cases_with_activity={case for case,g in groups if chosen in set(g[C.activity])}
    selected=filter_cases(events,tables['case_summary'],activities=[chosen])
    checked('Activity filtering retains entire matching histories',lambda:pd.testing.assert_frame_equal(selected.reset_index(drop=True),events.loc[events[C.case].isin(cases_with_activity)].reset_index(drop=True)))
    boundary=expected.start_timestamp.min().date()
    wanted=expected.index[expected.start_timestamp.dt.date.eq(boundary)]
    selected=filter_cases(events,tables['case_summary'],start_date=boundary,end_date=boundary)
    checked('Inclusive UTC first-event date filter',lambda:equal(set(selected[C.case]),set(wanted)))
    cutoff=float(np.median(spans))
    selected=filter_cases(events,tables['case_summary'],duration_range=(0,cutoff))
    checked('Inclusive duration filter in days',lambda:equal(set(selected[C.case]),set(expected.index[expected.elapsed_days.le(cutoff)])))
    resource=raw[C.resource].dropna().iloc[0]
    selected=filter_cases(events,tables['case_summary'],resources=[resource])
    checked('Resource filter keeps full histories',lambda:equal(set(selected[C.case]),set(raw.loc[raw[C.resource].eq(resource),C.case])))
    package=retrieve(ROOT,include_ml=True,local_case=False)
    validate_package(package)
    checked('Evidence schemas, fingerprints and model sources available',lambda:equal(package['unavailable'],[]))
    prompt=messages_for(package,1)
    checked('Prompt contains no case identifier column or raw histories',lambda:equal('case:concept:name' in json.dumps(prompt),False))
    bundle=load_bundle(ROOT)
    holdout=bundle['holdout']
    simulation={
        'model_id':bundle['model']['model_id'],'model_order':bundle['model']['order'],
        'all_criteria_met':holdout['all_criteria_met'],'acceptance':holdout['acceptance'],
        'metrics':{k:{'historical':v['historical'],'simulated':v['simulated'],'relative_error':v['relative_error']} for k,v in holdout['metrics'].items()},
        'scope':'Frozen simulation holdout; checked artifact/provenance integrity, not recalibrated or retuned',
        'uncertainty':holdout['uncertainty_scope']}
    with raw_path.open('rb') as f:raw_sha=hashlib.file_digest(f,'sha256').hexdigest()
    original=raw.drop(columns='_source_order')
    report={'checks':checks,'all_checks_passed':True,'source_sha256':raw_sha,
        'source_records':{'traces':traces,'empty_traces':empty,'cases':len(groups),'events':len(raw),'activities':raw[C.activity].nunique(),
            'resources':raw[C.resource].nunique(),'roles':raw['org:role'].nunique() if 'org:role' in raw else None,'variants':len(variants),'transition_occurrences':sum(map(len,gaps.values())),
            'duplicate_excess_records_retained':int(original.duplicated().sum()),'missing_values':original.isna().sum().to_dict(),
            'tied_case_timestamp_rows':int(raw.duplicated([C.case,C.timestamp],keep=False).sum()),
            'rejection_label_events':int(raw[C.activity].str.contains('REJECTED',regex=False).sum()),
            'cases_with_rejection_label':int(raw.loc[raw[C.activity].str.contains('REJECTED',regex=False),C.case].nunique())},
        'duration_days':expected.elapsed_days.describe(percentiles=[.05,.25,.5,.75,.9,.95,.99]).to_dict(),
        'evidence':{'package_id':package['package_id'],'items':len(package['evidence']),'kinds':sorted({e['kind'] for e in package['evidence']})},
        'simulation':simulation}
    path=ROOT/'outputs/reports/day17_24/analytical_validation.json'
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(report,indent=2,default=lambda x:int(x),allow_nan=False),encoding='utf-8')
    print(json.dumps({'checks_passed':len(checks),'records':report['source_records'],'baseline_all_criteria_met':simulation['all_criteria_met']},indent=2))
    return report

if __name__=='__main__':audit()
