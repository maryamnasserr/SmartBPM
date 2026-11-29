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
            # Navigation after the plain-language redesign: five sidebar pages; only Simulation &
            # Comparison has a second-level section radio. Former technical sections now live in the
            # collapsed "For analysts – technical details" expander or, on Performance & Machine
            # Learning, behind the "Show technical details" toggle (three tabs).
            def real_click(selector, text):
                # React-aria switches and Streamlit tabs ignore element.click(); send a real mouse click.
                rect = b.js('(()=>{const e=Array.from(document.querySelectorAll('+json.dumps(selector)+')).find(x=>x.innerText.trim().includes('+json.dumps(text)+'));if(!e)return null;e.scrollIntoView({block:"center"});const r=e.getBoundingClientRect();return [r.left+Math.min(12,r.width/2),r.top+r.height/2]})()')
                assert rect, 'Element not found: '+selector+' '+text
                for kind in ('mousePressed','mouseReleased'):
                    b.command('Input.dispatchMouseEvent',{'type':kind,'x':rect[0],'y':rect[1],'button':'left','clickCount':1})
            def nav(label, arrived):
                # settled() alone can pass before the rerun starts; wait for the target page's own text.
                b.click('[data-testid=stSidebar] [data-testid=stRadio] label',label)
                b.wait('!!document.body?.innerText.includes('+json.dumps(arrived)+')',seconds=180); settled()
            def open_analyst():
                label = json.dumps('For analysts – technical details')
                b.wait('Array.from(document.querySelectorAll("details")).some(d=>d.querySelector("summary")?.innerText.includes('+label+'))',seconds=180)
                b.js('Array.from(document.querySelectorAll("details")).filter(d=>!d.open&&d.querySelector("summary")?.innerText.includes('+label+')).forEach(d=>d.querySelector("summary").click())')
                b.wait('Array.from(document.querySelectorAll("details")).filter(d=>d.querySelector("summary")?.innerText.includes('+label+')).every(d=>d.open)',seconds=30)
                settled()
            def technical_toggle_on():
                # The toggle renders below the main view, after the slower content; wait for it first.
                b.wait('Array.from(document.querySelectorAll("[data-testid=stCheckbox]")).some(e=>e.innerText.includes("Show technical details"))',seconds=180)
                if not b.js('Array.from(document.querySelectorAll("[data-testid=stCheckbox] input")).some(i=>i.checked&&i.closest("[data-testid=stCheckbox]").innerText.includes("Show technical details"))'):
                    real_click('[data-testid=stCheckbox] label','Show technical details')
                b.wait("Array.from(document.querySelectorAll('[role=tab]')).some(t=>t.innerText.includes('Model evaluation & explanations'))",seconds=180)
                settled()
            def tab(label):
                real_click('[role=tab]',label)
                b.wait('Array.from(document.querySelectorAll("[role=tab]")).some(t=>t.innerText.trim().includes('+json.dumps(label)+')&&t.getAttribute("aria-selected")==="true")',seconds=30)
                settled()
            def page(label, text, setup=None):
                if setup:
                    setup()
                b.wait('document.body.innerText.includes('+json.dumps(text)+')',seconds=180)
                settled(); results['pages'][label] = True
            def scroll_to(text):
                b.js('(()=>{const e=Array.from(document.querySelectorAll("h1,h2,h3,h4,h5,p")).find(x=>x.innerText.includes('+json.dumps(text)+'));if(e)e.scrollIntoView({block:"start"})})()')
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
            # Overview: the former technical Overview is in the analyst expander.
            b.wait("!!document.body?.innerText.includes('How are travel declarations handled?')",seconds=180); settled()
            page('Overview','Time across the observed process',open_analyst); screenshot('overview')
            # Process Discovery: former Process Mining / Activities & resources sections are in its analyst expander.
            nav('Process Discovery','How does the process actually flow?')
            page('Process Discovery','Process Intelligence Workspace',open_analyst)
            page('Activities & resources','What happens, and who is recorded?')
            page('Process map','Process Intelligence Workspace'); scroll_to('Detailed process map'); screenshot('process_map')
            # Performance & Machine Learning: former three sections are tabs behind the technical-details toggle.
            nav('Performance & Machine Learning','Which declarations become slow, and can we spot them early?')
            technical_toggle_on()
            page('Performance & Machine Learning','Mean observed days',lambda: tab('Historical performance (filtered)'))
            page('Model data & methodology','Unresolved eligible cases',lambda: tab('Model data & partitions'))
            page('Predictive Analytics','HISTORICAL VALIDATION WORKBENCH',lambda: tab('Model evaluation & explanations')); screenshot('predictive')
            nav('AI Recommendations','Which process problem should we try to fix, and how?')
            page('AI Recommendations','SmartBPM AI Process Improvement Analyst')
            b.click('button','Load verified evidence')
            b.wait("document.body.innerText.includes('problems found')",seconds=180); settled()
            open_analyst()  # Evidence inspector and the evidence export are analyst details
            b.wait("document.body.innerText.includes('Evidence inspector')",seconds=180); settled()
            evidence = json.loads(download('Export selected verified evidence','smartbpm_verified_evidence*.json').read_text(encoding='utf-8'))
            assert evidence['evidence']
            # Simulation & Comparison: Process Simulation is now "Baseline model checks (analysts)".
            nav('Simulation & Comparison','What might happen if we change?')
            page('Simulation & Comparison','A. Baseline process',lambda: nav('Baseline model checks (analysts)','A. Baseline process'))
            b.click('button','Run baseline simulation')
            # Streamlit 1.66 keeps a selectbox's chosen value in its input, not in innerText.
            b.wait("document.body.innerText.includes('Latest custom validation run') || Array.from(document.querySelectorAll('[data-testid=stSelectbox] input')).some(i=>i.value==='Latest custom validation run')",seconds=180); settled()
            baseline = json.loads(download('Export simulation summary and validation (JSON)','smartbpm_baseline_validation*.json').read_text(encoding='utf-8'))
            assert baseline['reference_partition']=='validation'
            # Scenario Comparison is now "What might happen if we change?"; the former
            # "Approved Scenario & Comparison" heading is the page title question.
            page('Scenario Comparison','What might happen if we make the change?',lambda: nav('What might happen if we change?','What might happen if we make the change?'))
            b.click('button','Run baseline and approved scenario')
            b.wait("document.body.innerText.includes('Average time to finish')",seconds=180); settled()
            open_analyst()  # comparison table, charts and exports are analyst details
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
