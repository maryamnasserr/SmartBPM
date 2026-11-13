"""Bounded real Chromium UI/download check; no provider calls or approval writes."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import build_opener, ProxyHandler

import pandas as pd
from websockets.sync.client import connect

# The shared Edge/Chromium CDP helper was archived with the older browser checks.
sys.path.insert(0, str(Path(__file__).resolve().parent / 'archive'))
import verify_uat_browser as base  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='http://localhost:8510')
    parser.add_argument('--browser', default=r'C:\Program Files\Google\Chrome\Application\chrome.exe')
    args = parser.parse_args()
    out = ROOT/'outputs/reports/day33/browser'
    out.mkdir(parents=True, exist_ok=True)
    downloads = out/'downloads'; downloads.mkdir(exist_ok=True)
    profile = out/('profile_'+str(time.time_ns()))
    results = {'url':args.url, 'browser_connected':False, 'pages':{}, 'downloads':[],
               'passed':False, 'groq_generation_clicked':False, 'approval_modified':False}
    process = None
    stderr = (out/'browser.stderr.log').open('w', encoding='utf-8')
    try:
        process = subprocess.Popen([args.browser, '--headless=new', '--disable-gpu', '--in-process-gpu',
            '--disable-extensions', '--no-first-run', '--no-default-browser-check',
            '--remote-debugging-port=0', '--remote-allow-origins=*',
            '--user-data-dir='+str(profile), 'about:blank'],
            stdout=subprocess.DEVNULL, stderr=stderr, creationflags=subprocess.CREATE_NO_WINDOW)
        active = profile/'DevToolsActivePort'
        deadline = time.monotonic()+35
        while not active.exists() and time.monotonic() < deadline:
            time.sleep(.25)
        if not active.exists():
            results['browser_exit_code'] = process.poll()
            raise RuntimeError('Browser did not expose a DevTools endpoint within thirty-five seconds')
        port = int(active.read_text().splitlines()[0])
        opener = build_opener(ProxyHandler({}))
        with opener.open(f'http://127.0.0.1:{port}/json/list',timeout=5) as response:
            pages = json.load(response)
        target = next(p for p in pages if p['type']=='page')
        with connect(target['webSocketDebuggerUrl'], proxy=None, max_size=40_000_000, ping_interval=None) as socket:
            b = base.Browser(socket); base.OUT = out
            b.command('Page.enable'); b.command('Runtime.enable'); b.command('Log.enable')
            results['browser_connected'] = True
            b.command('Browser.setDownloadBehavior', {'behavior':'allow','downloadPath':str(downloads.resolve())})
            b.command('Emulation.setDeviceMetricsOverride',dict(width=1440,height=1000,deviceScaleFactor=1,mobile=False))
            b.command('Page.navigate',{'url':args.url})
            def settled():
                b.wait("document.querySelector('[data-testid=stApp]')?.getAttribute('data-test-script-state')==='notRunning'",seconds=180)
                assert b.js("document.querySelectorAll('[data-testid=stException]').length")==0
            def page(label, text):
                b.click('[data-testid=stSidebar] [data-testid=stRadio] label',label)
                b.wait('document.body.innerText.includes('+json.dumps(text)+')',seconds=180)
                settled(); results['pages'][label] = True
            def screenshot(name):
                b.screenshot(name+'.png')
            def download(label, pattern):
                before = {p.name:p.stat().st_mtime_ns for p in downloads.glob(pattern)}
                b.click('button', label)
                end = time.monotonic()+25
                while time.monotonic() < end:
                    files = [p for p in downloads.glob(pattern) if p.name not in before or p.stat().st_mtime_ns != before[p.name]]
                    if files:
                        result = max(files,key=lambda p:p.stat().st_mtime_ns)
                        results['downloads'].append(result.name)
                        return result
                    time.sleep(.25)
                raise AssertionError('Download not received: '+label)
            b.wait("document.body.innerText.includes('Time across the observed process')",seconds=180); settled()
            results['pages']['Overview'] = True; screenshot('overview')
            page('Process Discovery','Process Intelligence Workspace')
            page('Activities & resources','What happens, and who is recorded?')
            page('Process map','Process Intelligence Workspace'); screenshot('process_map')
            page('Performance & Machine Learning','Mean observed days')
            page('Model data & methodology','Unresolved eligible cases')
            page('Predictive Analytics','HISTORICAL VALIDATION WORKBENCH'); screenshot('predictive')
            page('AI Recommendations','SmartBPM AI Process Improvement Analyst')
            b.click('button','Load verified evidence')
            b.wait("document.body.innerText.includes('Evidence inspector')",seconds=180); settled()
            evidence = json.loads(download('Export selected verified evidence','smartbpm_verified_evidence*.json').read_text(encoding='utf-8'))
            assert evidence['evidence']
            page('Simulation & Comparison','A. Baseline process')
            b.click('button','Run baseline simulation')
            b.wait("document.body.innerText.includes('Latest custom validation run')",seconds=180); settled()
            baseline = json.loads(download('Export simulation summary and validation (JSON)','smartbpm_baseline_validation*.json').read_text(encoding='utf-8'))
            assert baseline['reference_partition']=='validation'
            page('Scenario Comparison','Approved Scenario & Comparison')
            b.click('button','Run baseline and approved scenario')
            b.wait("document.body.innerText.includes('Baseline versus proposed scenario')",seconds=180); settled()
            results['visible_plotly_charts'] = b.js("Array.from(document.querySelectorAll('[data-testid=stPlotlyChart]')).filter(e=>e.getClientRects().length && e.getBoundingClientRect().height>100).length")
            assert results['visible_plotly_charts'] > 0
            screenshot('comparison')
            report = json.loads(download('Export scenario comparison (JSON)','smartbpm_scenario_comparison*.json').read_text(encoding='utf-8'))
            table = pd.read_csv(download('Export comparison table (CSV)','smartbpm_scenario_comparison*.csv'))
            events = pd.read_csv(download('Export scenario synthetic events (first replication)','smartbpm_scenario_SYNTHETIC*.csv'))
            assert report['intervention']['approval_status']=='approved' and report['causal_duration_benefit_estimated'] is False
            assert len(table)==len(report['comparison'])
            assert events['synthetic'].all() and events['case:concept:name'].nunique()==report['cases_per_replication']
            results['exports_parsed_and_consistent'] = True
            results['runtime_exception_count'] = sum(e['method']=='Runtime.exceptionThrown' for e in b.events)
            results['browser_error_log_count'] = sum(e['method']=='Log.entryAdded' and e.get('params',{}).get('entry',{}).get('level')=='error' for e in b.events)
            assert results['runtime_exception_count']==0 and results['browser_error_log_count']==0
            results['passed'] = True
            b.command('Browser.close')
    except Exception as exc:
        results['failure_type'] = type(exc).__name__
        results['failure_stage'] = 'UI/download checks' if results['browser_connected'] else 'browser startup/CDP connection'
        # This verifier never enters a secret or calls a provider; avoid raw bodies.
        results['failure_message'] = str(exc)[:500]
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
        stderr.close()
        (out/'verification.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
    print(json.dumps(results,indent=2))
    return 0 if results['passed'] else 1


if __name__=='__main__':
    raise SystemExit(main())
