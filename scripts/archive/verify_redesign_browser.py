"""Rendered browser smoke checks at common laptop and desktop widths."""
import base64
import json
import time
from pathlib import Path
from urllib.request import urlopen
from websockets.sync.client import connect
ROOT=Path(__file__).resolve().parents[2]

def main():
    target=next(p for p in json.load(urlopen('http://127.0.0.1:9222/json/list')) if p['type']=='page')
    results=[]
    with connect(target['webSocketDebuggerUrl'],max_size=20_000_000) as socket:
        counter=0
        def command(method,params=None):
            nonlocal counter
            counter+=1
            socket.send(json.dumps(dict(id=counter,method=method,params=params or {})))
            while True:
                reply=json.loads(socket.recv(timeout=45))
                if reply.get('id')==counter:
                    if 'error' in reply: raise RuntimeError(reply['error'])
                    return reply.get('result',{})
        def js(expression):
            result=command('Runtime.evaluate',{'expression':expression,'returnByValue':True})
            if 'exceptionDetails' in result: raise RuntimeError(result['exceptionDetails'])
            return result.get('result',{}).get('value')
        def wait(expression):
            end=time.monotonic()+90
            while time.monotonic()<end:
                if js(expression): return
                time.sleep(.4)
            raise AssertionError(expression)
        def navigate(label):
            js("Array.from(document.querySelectorAll('[data-testid=stRadio] label')).find(x=>x.innerText.trim()==="+json.dumps(label)+").click()")
        command('Page.enable')
        command('Page.navigate',{'url':'http://127.0.0.1:8501'})
        wait("document.body.innerText.includes('Matching declarations') && document.querySelectorAll('.js-plotly-plot').length===2")
        for width,height in [(1366,768),(1920,1080)]:
            command('Emulation.setDeviceMetricsOverride',dict(width=width,height=height,deviceScaleFactor=1,mobile=False))
            time.sleep(1)
            assert js("!document.querySelector('[data-testid=stException]')")
            assert js("document.documentElement.scrollWidth<=window.innerWidth")
            metrics=js("Array.from(document.querySelectorAll('[data-testid=stMetricValue]')).map(x=>x.innerText)")
            assert metrics[:3]==['10,500','56,437','17'],metrics
            shot=command('Page.captureScreenshot',{'format':'png','captureBeyondViewport':False})
            (ROOT/f'outputs/reports/redesign_overview_{width}.png').write_bytes(base64.b64decode(shot['data']))
            results.append(dict(width=width,height=height,overview_metrics=metrics,no_document_overflow=True))
        navigate('Process Discovery')
        wait("document.body.innerText.includes('Process map')")
        navigate('Case explorer')
        wait("document.body.innerText.includes('What happened to this declaration?')")
        assert js("!document.querySelector('[data-testid=stException]')")
        results.append(dict(case_explorer_rendered=True))
    (ROOT/'outputs/reports/redesign_browser_verification.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
    print(json.dumps(results))
if __name__=='__main__':main()
