"""Edge CDP smoke check for unconfigured generation and real evidence export.

Start Streamlit on 8507 and a dedicated headless Edge CDP on 9227.
Saved-review behavior is tested separately with explicitly seeded AppTest fixtures.
"""
import json
from pathlib import Path
from urllib.request import urlopen
from websockets.sync.client import connect
import verify_uat_browser as base
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'outputs/reports/browser_checks/day17_24'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    base.OUT = OUT
    base.PAGES['AI Recommendations'] = 'AI recommendations are not yet configured'
    page = next(p for p in json.load(urlopen('http://127.0.0.1:9227/json/list', timeout=10)) if p['type'] == 'page')
    results = {'mode':'Unconfigured; real analytical evidence only', 'checks':{}}
    with connect(page['webSocketDebuggerUrl'], max_size=30_000_000, ping_interval=None) as socket:
        b = base.Browser(socket)
        try:
            b.command('Page.enable')
            b.command('Page.navigate', {'url':'http://127.0.0.1:8507'})
            b.wait("document.body.innerText.includes('Time across the observed process')", seconds=120)
            b.nav('AI Recommendations')
            results['checks']['unconfigured_notice'] = True
            assert not b.js("Array.from(document.querySelectorAll('button')).some(x=>x.innerText==='Check provider connection')")
            b.click('button', 'Load verified evidence')
            b.wait("document.body.innerText.includes('Evidence inspector')", seconds=120)
            assert b.js("Array.from(document.querySelectorAll('button')).find(x=>x.innerText==='Generate recommendations')?.disabled")
            assert b.js("Array.from(document.querySelectorAll('button')).some(x=>x.innerText==='Export selected verified evidence')")
            assert b.js("document.querySelectorAll('[data-testid=stException]').length") == 0
            results['checks']['evidence_and_disabled_generation'] = True
            for width,height in [(1366,768),(1920,1080)]:
                b.command('Emulation.setDeviceMetricsOverride',dict(width=width,height=height,deviceScaleFactor=1,mobile=False))
                b.wait('window.innerWidth==='+str(width))
                assert b.js('document.documentElement.scrollWidth<=window.innerWidth')
                b.screenshot(f'recommendations_{width}.png')
            results['passed'] = True
        except Exception as exc:
            results.update(passed=False,failure_type=type(exc).__name__)
            raise
        finally:
            (OUT/'verification.json').write_text(json.dumps(results,indent=2),encoding='utf-8')

if __name__=='__main__': main()
