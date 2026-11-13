"""Repeatable real-data UI verification; isolated review never approves production.

No Groq calls are made. A saved live Groq generation is validated on repository
read. Fresh live generation requires credentials and a separate explicit action.
"""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))


def main():
    from streamlit.testing.v1 import AppTest
    from smartbpm.ui_recommendations import repository_for
    from smartbpm.recommendation_repository import RecommendationRepository
    from smartbpm.recommendation_evidence import retrieve
    from smartbpm.simulation.common import write_json, protected_hashes
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--isolated-review',action='store_true',help='Automate review in a copy of storage; never marks production human approval')
    parser.add_argument('--recommendation-id')
    args=parser.parse_args()
    before=protected_hashes(ROOT)
    source=repository_for(ROOT)
    records=[r for r in source.recommendations() if not r['generation']['metadata']['mock'] and r['content']['intervention_type']=='repeat_probability_adjustment']
    record=next((r for r in records if not args.recommendation_id or r['recommendation_id']==args.recommendation_id),None)
    if not record:
        raise SystemExit('No saved validated real repetition recommendation available; generate one explicitly first.')
    rid=record['recommendation_id']
    result={'recommendation_id':rid,'production_approval_status':record['review_status'],
            'approval_origin':'automated isolated UI verification' if args.isolated_review else 'existing production human review',
            'current_credential_present':bool(os.environ.get('GROQ_API_KEY','').strip()),
            'fresh_live_request_count':0,'fresh_live_verified':False,'pages':{}}
    scope=record['generation']['package']['scope']
    package=retrieve(ROOT,None if scope=='full_log' else scope.removeprefix('cases_containing:'),include_ml=False)
    current={e['evidence_id']:e for e in package['evidence']}
    result['evidence_current']=all(e['evidence_id'] in current and current[e['evidence_id']]==e for e in record['evidence_provenance'])
    if not result['evidence_current']:
        raise SystemExit('Saved evidence is stale; no scenario was run.')
    database=source.path
    if args.isolated_review:
        database=ROOT/'outputs/recommendations/day32_isolated_verification.sqlite3'
        # Recreate only this explicitly named verification copy using SQLite backup.
        with source.connect() as src, sqlite3.connect(database) as dst:
            src.backup(dst)
    elif record['review_status']!='approved':
        raise SystemExit('Production recommendation remains pending/rejected. Human approval or --isolated-review is required.')
    with patch.dict(os.environ,{'SMARTBPM_RECOMMENDATION_DB':str(database)}), patch('requests.post',side_effect=AssertionError('Verification must not make an unrequested provider call')):
        app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=180).run()
        def check(name):
            if app.exception:
                raise AssertionError('UI exception on '+name)
            result['pages'][name]=True
        check('Overview')
        for page,sections in [('Process Discovery',['Process Mining','Activities & resources','Variants & repetition','Case explorer','Case boundaries']),
                              ('Performance & Machine Learning',['Performance Investigation','ML Preparation','Predictive Analytics'])]:
            app.sidebar.radio[0].set_value(page).run()
            for section in sections:
                app.sidebar.radio[1].set_value(section).run();check(section)
        app.sidebar.radio[0].set_value('AI Recommendations').run();check('AI Recommendations')
        if args.isolated_review:
            next(t for t in app.text_area if t.key=='notes_'+rid).set_value('Automated isolated verification of hypothetical mixture scenario only; not production human or process-owner approval.')
            next(s for s in app.selectbox if s.key=='decision_'+rid).set_value('approved')
            next(c for c in app.checkbox if c.key=='checked_'+rid).check()
            next(b for b in app.button if b.key=='FormSubmitter:review_'+rid+'-Save review').click().run()
            check('Isolated approval')
        app.sidebar.radio[0].set_value('Simulation & Comparison').run();check('Process Simulation')
        app.sidebar.radio[1].set_value('Scenario Comparison').run();check('Scenario Comparison')
        next(s for s in app.selectbox if s.label=='Approved recommendation').set_value(rid).run()
        next(b for b in app.button if b.label=='Run baseline and approved scenario').click().run()
        check('Executed paired comparison')
        if app.error:
            raise AssertionError('Scenario run rejected: '+'; '.join(x.value for x in app.error))
        run=app.session_state['scenario_result']
        result['chart_count']=len(app.get('plotly_chart'))
        result['comparison']=run['report']['comparison']
        result['original_value']=run['report']['original_value'];result['proposed_value']=run['report']['proposed_value']
        result['scenario_name']=run['report']['scenario_name'];result['seeds']=run['report']['seeds']
        result['reconstruction_ok']=run['report']['baseline_validation']['reconstruction_ok']
        result['sampling_criteria_met']=run['report']['baseline_validation']['all_sampling_criteria_met']
        write_json(ROOT/'outputs/reports/day30_32/scenario_comparison.json',run['report'])
        import pandas as pd
        pd.DataFrame(run['report']['comparison']).to_csv(ROOT/'outputs/reports/day30_32/scenario_comparison.csv',index=False)
        for arm in ['baseline','scenario']:
            run[arm+'_events'].to_csv(ROOT/f'outputs/simulations/day32_{arm}_SYNTHETIC.csv',index=False)
    result['protected_artifacts_unchanged']=before==protected_hashes(ROOT)
    result['production_approval_unchanged']=next(r for r in source.recommendations() if r['recommendation_id']==rid)['review_status']==record['review_status']
    write_json(ROOT/'outputs/reports/day30_32/workflow_verification.json',result)
    print(json.dumps(result,indent=2))
    return 0


if __name__=='__main__':raise SystemExit(main())
