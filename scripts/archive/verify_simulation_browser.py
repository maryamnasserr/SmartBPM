"""Actual Edge CDP verification of baseline-only controls, charts and exports.

Requires a dedicated app on 8508 and hidden/headless Edge CDP on 9228.
No LLM, model retraining or final-holdout rerun is triggered.
"""
import json
from pathlib import Path
import time
from urllib.request import urlopen

from websockets.sync.client import connect
import verify_uat_browser as base

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT/'outputs/reports/browser_checks/day16_17'


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    base.OUT = OUT
    base.PAGES['Process Simulation'] = 'EVENT-LOG-CALIBRATED STOCHASTIC PROCESS SIMULATION'
    pages = json.load(urlopen('http://127.0.0.1:9228/json/list',timeout=10))
    page = next(p for p in pages if p['type'] == 'page')
    results = {'checks':{},'real_browser':True,'improved_scenarios_executed':False}
    downloads = OUT/'downloads'
    downloads.mkdir(exist_ok=True)
    with connect(page['webSocketDebuggerUrl'],max_size=30_000_000,ping_interval=None) as socket:
        b = base.Browser(socket)
        try:
            b.command('Page.enable'); b.command('Runtime.enable')
            b.command('Browser.setDownloadBehavior',{'behavior':'allow','downloadPath':str(downloads.resolve())})
            b.command('Emulation.setDeviceMetricsOverride',{'width':1440,'height':1100,'deviceScaleFactor':1,'mobile':False})
            b.command('Page.navigate',{'url':'http://127.0.0.1:8508'})
            b.wait("document.body.innerText.includes('Time across the observed process')",seconds=120)
            b.nav('Process Simulation')
            b.wait("document.body.innerText.includes('Predefined baseline acceptance criteria are NOT all met')",seconds=120)
            b.wait("!!document.querySelector('input[aria-label=\"Synthetic cases\"]') && !!document.querySelector('input[aria-label=\"Replications\"]')",seconds=60)
            results['checks']['navigation_and_honest_acceptance_warning'] = True
            assert b.js("document.querySelectorAll('[data-testid=stMetric]').length") == 7
            b.js("(()=>{let e=document.querySelector('input[aria-label=\"Synthetic cases\"]');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(e,'100');e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));e.blur()})()")
            b.js("(()=>{let e=document.querySelector('input[aria-label=\"Replications\"]');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(e,'2');e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));e.blur()})()")
            b.click('button','Run baseline simulation')
            b.wait("document.body.innerText.includes('Reference: simulation validation')",seconds=120)
            b.wait("document.querySelector('[data-testid=stApp]')?.getAttribute('data-test-script-state')==='notRunning'",seconds=120)
            results['checks']['custom_run_uses_validation_only'] = True
            for name in ['Duration','Event counts','Activities','Transitions','Variants','Repetition and endpoints']:
                b.click('[data-testid=stTab]',name)
                assert b.js("document.querySelectorAll('[data-testid=stException]').length") == 0
            results['checks']['comparison_tabs'] = True
            assert b.js("document.querySelectorAll('.js-plotly-plot').length") >= 6
            b.click('button','Export simulation summary and validation (JSON)')
            deadline = time.monotonic()+20
            exported = None
            while time.monotonic() < deadline:
                files = list(downloads.glob('smartbpm_baseline_validation*.json'))
                if files:
                    exported = json.loads(max(files,key=lambda p:p.stat().st_mtime).read_text())
                    break
                time.sleep(.25)
            assert exported and exported['reference_partition'] == 'validation'
            assert exported['cases_per_replication'] == 100
            results['checks']['download_readback'] = True
            b.js("document.querySelector('[data-testid=stForm]').scrollIntoView()")
            b.screenshot('baseline_desktop.png')
            b.command('Emulation.setDeviceMetricsOverride',{'width':390,'height':844,'deviceScaleFactor':1,'mobile':True})
            b.wait('window.innerWidth===390')
            assert b.js('document.documentElement.scrollWidth<=window.innerWidth')
            assert b.js("document.querySelectorAll('[data-testid=stException]').length") == 0
            b.screenshot('baseline_mobile.png')
            results['checks']['mobile_no_page_overflow'] = True
            results['passed'] = True
        except Exception as exc:
            results['passed'] = False
            results['failure_type'] = type(exc).__name__
            try:
                b.screenshot('failure.png')
            except Exception:
                pass
            raise
        finally:
            (OUT/'verification.json').write_text(json.dumps(results,indent=2)+'\n',encoding='utf-8')


if __name__ == '__main__':
    main()
