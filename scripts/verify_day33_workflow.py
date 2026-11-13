"""Read-only real-data AppTest and actual download-payload verification.

Captures the data passed to real Streamlit download widgets. This checks export
contents; it does not claim browser clicks or filesystem downloads succeeded.
No model request or review-state mutation is permitted by this verifier.
"""
from io import StringIO
import json
from pathlib import Path
import sys
from unittest.mock import patch

import numpy as np
import pandas as pd
import streamlit as st
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from smartbpm.dashboard import C
from smartbpm.recommendation_evidence import retrieve
from smartbpm.simulation.common import write_json, digest, protected_hashes
from smartbpm.simulation.evaluation import profile
from smartbpm.ui_recommendations import repository_for


def main():
    out = ROOT/'outputs/reports/day33'
    out.mkdir(parents=True,exist_ok=True)
    repository = repository_for(ROOT)
    before_reviews = digest([(r['recommendation_id'],r['review_history']) for r in repository.recommendations()])
    before_generations = digest(repository.generations())
    before_files = protected_hashes(ROOT)
    approved = [r for r in repository.recommendations() if r['review_status']=='approved' and not r['generation']['metadata']['mock']]
    if not approved:
        raise ValueError('No real human-approved recommendation is available; this verifier will not create approval')
    record = approved[0]
    captured = {}
    download = st.download_button
    def capture(label, data, *args, **kwargs):
        filename = kwargs.get('file_name')
        if filename and isinstance(data,(bytes,str)):
            captured[filename] = {'label':label,'data':data,'mime':kwargs.get('mime')}
        return download(label,data,*args,**kwargs)
    result = {'passed':False,'provider_requests':0,'approval_modified':False,'pages':{},'exports':[]}
    app = None
    try:
        with patch('streamlit.download_button',capture), patch('requests.post',side_effect=AssertionError('No provider request authorized for Day 33 verification')):
            app = AppTest.from_file(str(ROOT/'app.py'),default_timeout=180).run()
            def check(name):
                assert not app.exception, name+' raised a UI exception'
                assert not app.error, name+' displayed an unexpected error'
                result['pages'][name] = {'chart_elements':len(app.get('plotly_chart')),
                    'tables':len(app.dataframe),'metrics':len(app.metric)}
            def text():
                return ' '.join(x.value for x in [*app.markdown,*app.caption,*app.info,*app.warning,*app.success])
            check('Overview')
            total = next(m.value for m in app.metric if m.label=='Declarations') if any(m.label=='Declarations' for m in app.metric) else app.metric[0].value
            app.sidebar.multiselect[0].set_value([]).run()
            assert app.metric[0].value=='0'
            next(b for b in app.sidebar.button if b.label=='Reset filters').click().run()
            assert app.metric[0].value==total
            result['filter_clear_and_reset'] = True
            for page,sections in [('Process Discovery',['Process Mining','Activities & resources','Variants & repetition','Case explorer','Case boundaries']),
                                  ('Performance & Machine Learning',['Performance Investigation','ML Preparation','Predictive Analytics'])]:
                app.sidebar.radio[0].set_value(page).run()
                for section in sections:
                    app.sidebar.radio[1].set_value(section).run(); check(section)
                    if section=='Predictive Analytics':
                        result['ML_disclaimers_visible'] = any(word in text().lower() for word in ['historical','causal','validation'])
            app.sidebar.radio[0].set_value('AI Recommendations').run(); check('AI Recommendations')
            assert record['recommendation_id'] in text() or any(record['content']['title'] in e.label for e in app.expander)
            next(b for b in app.button if b.label=='Load verified evidence').click().run(); check('Verified evidence')
            scope = record['generation']['package']['scope']
            current = retrieve(ROOT,None if scope=='full_log' else scope.removeprefix('cases_containing:'),include_ml=False)
            lookup = {e['evidence_id']:e for e in current['evidence']}
            assert all(lookup[e['evidence_id']]==e for e in record['evidence_provenance'])
            result['saved_recommendation_evidence_current'] = True
            result['approval_status'] = record['review_status']
            assert all(field in record['content'] for field in ['assumptions','risks','uncertainty'])
            app.sidebar.radio[0].set_value('Simulation & Comparison').run(); check('Baseline simulation')
            next(b for b in app.button if b.label=='Run baseline simulation').click().run(); check('Executed temporal baseline')
            result['temporal_baseline_accepted'] = app.session_state['trace_current']['report']['all_criteria_met']
            app.sidebar.radio[1].set_value('Scenario Comparison').run(); check('Scenario Comparison')
            next(s for s in app.selectbox if s.label=='Approved recommendation').set_value(record['recommendation_id']).run()
            next(b for b in app.button if b.label=='Run baseline and approved scenario').click().run(); check('Executed approved scenario')
            run = app.session_state['scenario_result']; report = run['report']
            assert report['baseline_validation']['reconstruction_ok'] and report['baseline_validation']['all_sampling_criteria_met']
            assert report['causal_duration_benefit_estimated'] is False
            assert 'do not estimate time saved' in text(), 'Duration limitation banner missing'
            assert 'not independent predictive validation' in text(), 'Reconstruction validation limitation banner missing'
            result['simulation_limitations_visible'] = True
            result['scenario_recommendation_id'] = report['recommendation_id']
            result['comparison'] = report['comparison']
            for filename in ['smartbpm_verified_evidence.json','smartbpm_baseline_validation.json',
                             'smartbpm_scenario_comparison.json','smartbpm_scenario_comparison.csv',
                             'smartbpm_baseline_SYNTHETIC.csv','smartbpm_scenario_SYNTHETIC.csv']:
                exported = captured[filename]['data']
                raw = exported.encode('utf-8') if isinstance(exported,str) else exported
                if filename.endswith('.json'):
                    parsed = json.loads(raw)
                    if 'scenario_comparison' in filename:
                        assert parsed==report
                    elif 'verified_evidence' in filename:
                        assert parsed['evidence']
                    else:
                        assert parsed['reference_partition']=='validation'
                else:
                    parsed = pd.read_csv(StringIO(raw.decode('utf-8')))
                    if 'comparison' in filename:
                        assert len(parsed)==len(report['comparison'])
                        for metric in ['baseline','scenario','absolute_difference','percentage_difference']:
                            assert np.allclose(parsed[metric],[r[metric] for r in report['comparison']])
                    else:
                        arm = 'baseline' if 'baseline' in filename else 'scenario'
                        parsed[C.timestamp] = pd.to_datetime(parsed[C.timestamp],format='ISO8601',utc=True)
                        assert parsed.synthetic.all() and parsed[C.case].nunique()==report['cases_per_replication']
                        measured = profile(parsed)
                        expected = report['first_replication_profiles'][arm]
                        for metric,value in measured['metrics'].items():
                            assert np.isclose(value,expected['metrics'][metric])
                (out/filename).write_bytes(raw)
                result['exports'].append({'filename':filename,'bytes':len(raw),'parsed_and_consistent':True,
                    'verification':'actual Streamlit widget payload; browser delivery unverified'})
            result['passed'] = True
    except Exception as exc:
        result['failure_type'] = type(exc).__name__
        result['failure_message'] = str(exc)[:500]
        result['UI_exception_count'] = len(app.exception) if app is not None else None
    finally:
        result['protected_artifacts_unchanged'] = before_files==protected_hashes(ROOT)
        result['generations_unchanged'] = before_generations==digest(repository.generations())
        result['reviews_unchanged'] = before_reviews==digest([(r['recommendation_id'],r['review_history']) for r in repository.recommendations()])
        if not all(result[k] for k in ['protected_artifacts_unchanged','generations_unchanged','reviews_unchanged']):
            result['passed'] = False
        write_json(out/'workflow.json',result)
    print(json.dumps(result,indent=2))
    return 0 if result['passed'] else 1


if __name__=='__main__':
    raise SystemExit(main())
