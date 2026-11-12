"""Real headless Chromium smoke checks; isolated storage, no key, no live Groq calls."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

from websockets.sync.client import connect
import verify_uat_browser as base

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'outputs/reports/rag/browser'


def free_port():
    with socket.socket() as probe:
        probe.bind(('127.0.0.1',0))
        return probe.getsockname()[1]


def wait_json(url,process,timeout=45):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if process.poll() is not None:
            raise RuntimeError('Verification process exited; inspect isolated logs')
        try:
            with urlopen(url,timeout=2) as response:
                return json.load(response)
        except (OSError,ValueError):
            time.sleep(.25)
    raise RuntimeError('Local verification endpoint did not become ready')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser',default='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe')
    args=parser.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    port,cdp=free_port(),free_port()
    edge=Path(args.browser)
    if not edge.is_file():
        raise RuntimeError('Edge unavailable; use docs/archive/RAG_UI_UX_CHECKLIST.md')
    environment=os.environ.copy();environment.pop('GROQ_API_KEY',None)
    environment['SMARTBPM_RECOMMENDATION_DB']=str(OUT/'isolated.sqlite3')
    flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
    streams=[];processes=[]
    result={'browser':str(edge),'mode':'real app, no provider key, isolated review storage',
            'checks':{},'generation_tested':False,'approval_simulation_browser_tested':False}
    try:
        for name in ('streamlit','edge'):
            streams.append((OUT/(name+'.log')).open('w',encoding='utf-8'))
        server=subprocess.Popen([sys.executable,'-m','streamlit','run',str(ROOT/'app.py'),
            '--server.headless=true','--server.address=127.0.0.1','--server.port='+str(port)],
            cwd=ROOT,env=environment,stdout=streams[0],stderr=subprocess.STDOUT,creationflags=flags)
        processes.append(server)
        browser=subprocess.Popen([str(edge),'--headless=new','--disable-gpu','--in-process-gpu','--no-first-run',
            '--no-default-browser-check','--disable-extensions','--remote-debugging-port='+str(cdp),
            '--remote-debugging-address=127.0.0.1','--user-data-dir='+str(OUT/('profile_'+str(cdp))),
            'about:blank'],stdout=streams[1],stderr=subprocess.STDOUT,creationflags=flags)
        processes.append(browser)
        pages=wait_json(f'http://127.0.0.1:{cdp}/json/list',browser)
        page=next(p for p in pages if p['type']=='page')
        base.OUT=OUT
        with connect(page['webSocketDebuggerUrl'],proxy=None,max_size=30_000_000,ping_interval=None) as connection:
            b=base.Browser(connection)
            b.command('Page.enable');b.command('Network.enable')
            b.command('Browser.setDownloadBehavior',{'behavior':'allow','downloadPath':str((OUT/'downloads').resolve())})
            b.command('Page.navigate',{'url':f'http://127.0.0.1:{port}'})
            b.wait("document.body.innerText.includes('SmartBPM') && document.querySelectorAll('[data-testid=stRadio]').length>0",seconds=55)
            b.click('[data-testid=stRadio] label','AI Recommendations')
            b.wait("document.body.innerText.includes('SmartBPM AI Process Improvement Analyst')")
            b.click('[data-testid=stCheckbox] label','Ground recommendations with documented process knowledge (RAG)')
            b.wait("document.body.innerText.includes('RAG ready')")
            result['checks']['knowledge_readiness']=True
            b.click('button','Load verified evidence')
            b.wait("document.body.innerText.includes('Relevant process knowledge')",seconds=55)
            b.wait("document.body.innerText.includes('OFF-003')")
            result['checks']['real_evidence_and_retrieved_sources']=True
            b.js("Array.from(document.querySelectorAll('[data-testid=stExpander] summary')).find(x=>x.innerText.includes('OFF-003')).click()")
            b.wait("document.body.innerText.includes('After rejection, an employee')")
            assert b.js("Array.from(document.querySelectorAll('a')).some(x=>x.href==='https://www.tf-pm.org/competitions-awards/bpi-challenge/2020')")
            result['checks']['source_details_and_link']=True
            b.click('button','Export retrieved source snapshot')
            deadline=time.monotonic()+10
            download=OUT/'downloads/smartbpm_rag_sources.json'
            while not download.exists() and time.monotonic()<deadline:
                time.sleep(.2)
            snapshot=json.loads(download.read_text(encoding='utf-8'))
            assert snapshot['passages'] and snapshot['knowledge_version']
            result['checks']['source_snapshot_download']=True
            for width,height in [(1366,900),(390,844)]:
                b.command('Emulation.setDeviceMetricsOverride',dict(width=width,height=height,deviceScaleFactor=1,mobile=width<500))
                b.wait('innerWidth=='+str(width))
                b.wait('document.documentElement.scrollWidth<=innerWidth')
                assert b.js("document.querySelectorAll('[data-testid=stException]').length")==0
                b.screenshot('rag_'+str(width)+'.png')
            result['checks']['desktop_mobile_no_horizontal_overflow']=True
            requests=[event['params']['request']['url'] for event in b.events if event['method']=='Network.requestWillBeSent']
            assert not any('api.groq.com' in url for url in requests)
            result['checks']['no_browser_groq_requests']=True
            result['passed']=True
    except Exception as exc:
        result.update(passed=False,failure_type=type(exc).__name__,failure=str(exc))
        raise
    finally:
        for process in reversed(processes):
            process.terminate()
            try: process.wait(timeout=10)
            except subprocess.TimeoutExpired: process.kill()
        for stream in streams: stream.close()
        (OUT/'verification.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,indent=2))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
