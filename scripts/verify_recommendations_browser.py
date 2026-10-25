"""Real Edge CDP workflow verification; uses explicit MOCK, never calls an LLM.

Start the dedicated app on 8507 with SMARTBPM_RECOMMENDATION_DB pointing to
outputs/recommendations/browser_qa.sqlite3, and hidden Edge CDP on 9227.
"""
import json
from pathlib import Path
from urllib.request import urlopen

from websockets.sync.client import connect
import verify_uat_browser as base

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'outputs/reports/browser_checks/day13_15'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    base.OUT = OUT
    base.PAGES['AI Recommendations'] = 'SmartBPM AI Process Improvement Analyst'
    pages = json.load(urlopen('http://127.0.0.1:9227/json/list', timeout=10))
    page = next(p for p in pages if p['type'] == 'page')
    results = {'mode': 'MOCK only; no real model call', 'checks': {}}
    downloads = OUT/'downloads'
    downloads.mkdir(exist_ok=True)
    with connect(page['webSocketDebuggerUrl'], max_size=30_000_000, ping_interval=None) as socket:
        b = base.Browser(socket)
        try:
            b.command('Page.enable')
            b.command('Runtime.enable')
            b.command('Browser.setDownloadBehavior', {'behavior': 'allow', 'downloadPath': str(downloads.resolve())})
            b.command('Emulation.setDeviceMetricsOverride', {'width': 1440, 'height': 1100, 'deviceScaleFactor': 1, 'mobile': False})
            b.command('Page.navigate', {'url': 'http://127.0.0.1:8507'})
            b.wait("document.body.innerText.includes('Time across the observed process')", seconds=120)
            b.nav('AI Recommendations')
            results['checks']['navigation'] = True
            b.click('[data-testid=stRadio] label', 'Offline mock (no LLM)')
            b.wait("document.body.innerText.includes('MOCK responses only')")
            b.click('button', 'Load verified evidence')
            b.wait("document.body.innerText.includes('Evidence inspector')", seconds=120)
            b.wait("document.querySelector('[data-testid=stApp]')?.getAttribute('data-test-script-state')==='notRunning'", seconds=120)
            results['checks']['verified_evidence_loaded'] = True
            b.click('button', 'Generate recommendations')
            b.wait("document.body.innerText.includes('MOCK workflow completed')", seconds=120)
            b.wait("document.querySelector('[data-testid=stApp]')?.getAttribute('data-test-script-state')==='notRunning'", seconds=120)
            results['checks']['mock_generation'] = True
            b.js("Array.from(document.querySelectorAll('[data-testid=stExpander] summary')).find(x=>x.innerText.includes('MOCK ·')).click()")
            b.wait("Array.from(document.querySelectorAll('textarea')).length>0")
            b.js("(()=>{let t=Array.from(document.querySelectorAll('textarea'))[0];Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(t,'Browser QA: evidence, hypothetical scenarios and risks reviewed; feasibility requires process owners.');t.dispatchEvent(new Event('input',{bubbles:true}));t.blur()})()")
            b.select('Review decision', 'approved')
            b.js("Array.from(document.querySelectorAll('[data-testid=stCheckbox] label')).find(x=>x.innerText.includes('I reviewed')).click()")
            b.click('button', 'Save review')
            b.wait("Array.from(document.querySelectorAll('[data-testid=stMetric]')).some(x=>x.innerText.includes('Approved')&&x.innerText.includes('1'))")
            results['checks']['approval_with_notes'] = True
            b.click('button', 'Export approved MOCK examples (workflow testing only)')
            import time
            deadline = time.monotonic() + 20
            export = None
            while time.monotonic() < deadline:
                files = list(downloads.glob('smartbpm_MOCK_recommendations*.json'))
                if files:
                    export = json.loads(max(files, key=lambda p:p.stat().st_mtime).read_text())
                    break
                time.sleep(.25)
            assert export and export['contains_mock'] and export['recommendations'][0]['review_status'] == 'approved'
            assert not export['simulation_implemented']
            results['checks']['download_parsed_and_verified'] = True
            b.screenshot('recommendations_desktop.png')
            b.select('Review decision', 'rejected')
            b.click('button', 'Save review')
            b.wait("Array.from(document.querySelectorAll('[data-testid=stMetric]')).some(x=>x.innerText.includes('Rejected')&&x.innerText.includes('1'))")
            results['checks']['rejection'] = True
            b.command('Emulation.setDeviceMetricsOverride', {'width': 390, 'height': 844, 'deviceScaleFactor': 1, 'mobile': True})
            b.wait('window.innerWidth===390')
            assert b.js('document.documentElement.scrollWidth<=window.innerWidth')
            assert b.js("document.querySelectorAll('[data-testid=stException]').length") == 0
            results['checks']['mobile_no_page_overflow'] = True
            b.screenshot('recommendations_mobile.png')
            results['passed'] = True
        except Exception as exc:
            results['passed'] = False
            results['failure_type'] = type(exc).__name__
            # DOM may contain only explicit mock output and public analytical evidence.
            try:
                b.screenshot('failure.png')
            except Exception:
                pass  # Preserve the original browser failure, even if CDP is gone.
            raise
        finally:
            (OUT/'verification.json').write_text(json.dumps(results, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
