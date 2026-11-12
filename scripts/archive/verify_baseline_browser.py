"""Real-browser integration test of the running SmartBPM server.

Uses a dedicated headless Edge profile; leaves the application server running.
"""
import argparse
import json
from pathlib import Path
import subprocess
import time
from urllib.request import urlopen
import pandas as pd
from websockets.sync.client import connect
import verify_uat_browser as base
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'outputs/reports/baseline_phase/browser'


def main():
    global OUT
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--url',default='http://localhost:8501')
    p.add_argument('--cdp-port',type=int,default=9231)
    p.add_argument('--browser', default=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe')
    p.add_argument('--output-dir', type=Path, default=OUT)
    args=p.parse_args()
    OUT=args.output_dir
    OUT.mkdir(parents=True,exist_ok=True);base.OUT=OUT
    downloads=OUT/'downloads';downloads.mkdir(exist_ok=True)
    profile=OUT/f'profile_{args.cdp_port}'
    edge=subprocess.Popen([args.browser,
        '--headless','--disable-gpu','--disable-background-networking','--no-first-run',
        '--remote-debugging-port='+str(args.cdp_port),'--user-data-dir='+str(profile),'about:blank'],
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    results={'url':args.url,'checks':{},'pages':{},'passed':False}
    try:
        endpoint=f'http://127.0.0.1:{args.cdp_port}/json/list'
        deadline=time.monotonic()+40
        while True:
            try:
                pages=json.load(urlopen(endpoint,timeout=2));break
            except Exception:
                if time.monotonic()>deadline:raise RuntimeError('Dedicated Edge CDP not available')
                time.sleep(.5)
        target=next(x for x in pages if x['type']=='page')
        with connect(target['webSocketDebuggerUrl'],max_size=40_000_000,ping_interval=None) as socket:
            b=base.Browser(socket)
            b.command('Page.enable');b.command('Runtime.enable')
            b.command('Browser.setDownloadBehavior',{'behavior':'allow','downloadPath':str(downloads.resolve())})
            b.command('Emulation.setDeviceMetricsOverride',dict(width=1366,height=768,deviceScaleFactor=1,mobile=False))
            b.command('Page.navigate',{'url':args.url})
            def settled():
                try:
                    b.wait("document.querySelector('[data-testid=stApp]')?.getAttribute('data-test-script-state')==='notRunning'",seconds=120)
                except AssertionError:
                    diagnostic=b.js("({apps:Array.from(document.querySelectorAll('[data-testid=stApp]')).map(x=>Object.fromEntries(Array.from(x.attributes).map(a=>[a.name,a.value]))),status:Array.from(document.querySelectorAll('[data-testid=stStatusWidget]')).map(x=>x.innerText),exceptions:document.querySelectorAll('[data-testid=stException]').length})")
                    (OUT/'diagnostic.json').write_text(json.dumps(diagnostic,indent=2),encoding='utf-8')
                    raise
                assert b.js("document.querySelectorAll('[data-testid=stException]').length")==0
            def nav(label,text):
                b.click('[data-testid=stRadio] label',label)
                b.wait('document.body?.innerText.includes('+json.dumps(text)+')',seconds=120)
                settled();results['pages'][label]=True
            def number(label,value):
                expression="document.querySelector('input[aria-label="+json.dumps(label)+"]')"
                b.js("(()=>{let e="+expression+";Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(e,"+json.dumps(str(value))+");e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));e.blur()})()")
            b.wait("document.body?.innerText.includes('Time across the observed process')",seconds=120);settled()
            results['pages']['Overview']=True
            source=pd.read_parquet(ROOT/'data/processed/domestic_declarations_cleaned.parquet')
            metrics=b.js("Array.from(document.querySelectorAll('[data-testid=stMetricValue]')).map(x=>x.innerText)")
            assert metrics[:2]==[f'{source["case:concept:name"].nunique():,}',f'{len(source):,}']
            results['checks']['overview_matches_source']=True
            nav('Process Discovery','Process Intelligence Workspace')
            b.wait("document.querySelector('[data-testid=stEChartsChart]')!==null",seconds=120)
            nav('Case explorer','What happened to this declaration?')
            identifier=str(source['case:concept:name'].iloc[0])
            b.js("document.querySelector('input[aria-label=\"Search by declaration ID\"]').focus()")
            b.command('Input.insertText',{'text':identifier});b.key('Enter',13)
            b.wait("document.body?.innerText.includes('1 matching declarations within the historical filters.')",seconds=120);settled()
            assert b.js("document.querySelector('input[aria-label=\"Select a declaration\"]')?.value")==identifier
            results['checks']['real_case_id_search']=True
            nav('Performance & Machine Learning','Mean observed days')
            nav('Predictive Analytics','HISTORICAL VALIDATION WORKBENCH')
            saved=json.loads((ROOT/'outputs/models/day11_12/validation_report.json').read_text())
            preferred=next(r for r in saved['comparison'] if r['family']==saved['preferred_model'])
            assert f"{preferred['average_precision']:.3f}" in b.text()
            b.click('[role=tab]','Validation evaluation')
            b.wait("document.body?.innerText.includes('Reliability curve')");settled()
            results['checks']['saved_ml_evaluation_connected']=True
            nav('Model data & methodology','Unresolved eligible cases')
            nav('AI Recommendations','SmartBPM AI Process Improvement Analyst')
            b.click('button','Load verified evidence')
            b.wait("document.body?.innerText.includes('Evidence inspector')",seconds=120);settled()
            assert not b.js("Array.from(document.querySelectorAll('button')).find(x=>x.innerText==='Generate recommendations')?.disabled")
            results['checks']['explicit_ai_action_and_real_evidence']=True
            nav('Simulation & Comparison','A. Baseline process')
            b.wait("document.body?.innerText.includes('D. Simulation results')",seconds=120);settled()
            for label,value in [('Synthetic cases',100),('Simulation seed',123),('Replications',2)]:number(label,value)
            b.click('button','Run baseline simulation')
            b.wait("document.body?.innerText.includes('SIMULATED: 100 cases per replication, 2 replications')",seconds=120);settled()
            assert b.js("document.querySelector('[data-testid=stMetricValue]').innerText")=='100'
            for label in ['Duration','Event counts','Activities','Transitions','Variants','Repetition and endpoints']:
                b.click('[role=tab]',label);settled()
            results['checks']['simulation_controls_and_comparison_tabs']=True
            def download(label,pattern):
                before={p.name:p.stat().st_mtime_ns for p in downloads.glob(pattern)}
                b.click('button',label)
                end=time.monotonic()+25
                while time.monotonic()<end:
                    files=[p for p in downloads.glob(pattern) if p.name not in before or p.stat().st_mtime_ns!=before[p.name]]
                    if files:return max(files,key=lambda p:p.stat().st_mtime_ns)
                    time.sleep(.3)
                raise AssertionError('Missing download: '+label)
            export=json.loads(download('Export simulation summary and validation (JSON)','smartbpm_baseline_validation*.json').read_text())
            assert export['reference_partition']=='validation' and export['cases_per_replication']==100 and export['replications']==2
            assert export['method']=='empirical whole-history bootstrap'
            csv=pd.read_csv(download('Export synthetic event log (CSV)','smartbpm_baseline_SYNTHETIC_events*.csv'))
            assert csv['synthetic'].all() and csv['case:concept:name'].nunique()==100
            assert len(csv)==export['first_replication_profile']['metrics']['events']
            results['checks']['real_simulation_exports_read_back']=True
            nav('Legacy (for comparison only)','EVENT-LOG-CALIBRATED STOCHASTIC PROCESS SIMULATION')
            nav('Complete-history baseline','A. Baseline process')
            b.wait("document.querySelector('[data-testid=stMetricValue]').innerText==='100'",seconds=120)
            results['checks']['custom_run_survives_method_navigation']=True
            results['screens']=[]
            for width,height in [(1366,768),(1920,1080)]:
                b.command('Emulation.setDeviceMetricsOverride',dict(width=width,height=height,deviceScaleFactor=1,mobile=False))
                b.wait('window.innerWidth==='+str(width))
                assert b.js('document.documentElement.scrollWidth<=window.innerWidth')
                b.js("document.querySelector('[data-testid=stForm]').scrollIntoView({block:'start'})")
                time.sleep(.5);b.screenshot(f'baseline_{width}.png')
                results['screens'].append({'width':width,'height':height,'no_document_overflow':True})
            results['passed']=True
            b.command('Browser.close')
    except Exception as exc:
        results['failure_type']=type(exc).__name__
        raise
    finally:
        if edge.poll() is None:
            edge.terminate()
        (OUT/'verification.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
    print(json.dumps(results,indent=2))

if __name__=='__main__':main()
