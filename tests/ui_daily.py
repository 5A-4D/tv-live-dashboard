"""Offline Daily theme checks using a clean Chromium profile and a simulated clock."""
from functools import partial
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from urllib.request import urlopen

from ui_service_news import Browser, Handler, ROOT


def check_daily(browser, url):
    browser.call('Page.enable')
    browser.call('Emulation.setDeviceMetricsOverride', dict(width=1280, height=720, deviceScaleFactor=1, mobile=False))
    browser.call('Page.addScriptToEvaluateOnNewDocument', {'source': """
        if (!localStorage.getItem('hal-daily-v1'))localStorage.setItem('hal-theme','winter');
        localStorage.setItem('hal-dim','off');
        // Exercise a DST-observing time zone even when the demo defaults to UTC.
        let config;
        Object.defineProperty(window,'HAL_CONFIG',{get(){return config},set(value){config={...value,timezone:'America/Chicago'}}});
        window.instant='2026-03-08T05:59:59Z';
        Date.now=()=>Date.parse(instant);
        window.step=(when)=>{instant=when; HALDaylight.refresh(false); return document.body.dataset.scene;};
        window.picker=()=>{halKey('menu');document.querySelectorAll('.setting-option')[4].click();};
        window.choose=i=>{picker();document.querySelectorAll('.theme-option')[i].click();};
        // Keep dashboard ticks on the simulated clock too.
        const OriginalDate=Date;
        window.Date=class extends OriginalDate {
          constructor(...args){super(...(args.length?args:[OriginalDate.now()]));}
        };
    """})
    browser.call('Page.navigate', {'url':url})
    browser.ready()
    scene='document.body.dataset.scene'
    first=browser.evaluate(scene)
    assert first is not None
    browser.check("document.body.dataset.theme==='daily' && !HALSnow.stats().running")
    browser.check("getComputedStyle(document.querySelector('#wallpaper-layer')).backgroundImage.includes('/daily/'+document.body.dataset.scene+'.webp')")
    browser.call('Page.reload')
    for _ in range(100):
        if browser.evaluate("performance.getEntriesByType('navigation')[0].type==='reload' && document.readyState==='complete'"):
            break
        time.sleep(.05)
    else:
        raise AssertionError('Reload failed')
    assert browser.evaluate(scene)==first
    second=browser.evaluate("step('2026-03-08T06:00:00Z')")
    assert second!=first
    for instant in ('2026-03-08T08:01:00Z','2026-03-09T04:59:59Z'):
        assert browser.evaluate("step('"+instant+"')")==second
    third=browser.evaluate("step('2026-03-09T05:00:00Z')")
    assert third!=second
    browser.evaluate("halVisibility(false);instant='2026-11-01T06:30:00Z';halVisibility(true)")
    fourth=browser.evaluate(scene)
    assert fourth!=third and browser.evaluate("step('2026-11-01T07:30:00Z')")==fourth
    browser.evaluate('choose(1)')
    browser.check("document.body.classList.contains('winter') && HALSnow.stats().running")
    browser.evaluate('choose(2)')
    browser.check("getComputedStyle(document.querySelector('#wallpaper-layer')).display==='none'")
    browser.evaluate('choose(0)')
    browser.check("!HALSnow.stats().running && localStorage.getItem('hal-dim')==='off'")
    assert browser.evaluate(scene)==fourth
    order=[first,second,third,fourth]+browser.evaluate("""Array.from({length:122},(_,i)=>{
        refreshDailyScene('test-day-'+i); return document.body.dataset.scene;
    })""")
    for i in range(0,126,42):
        assert set(map(int,order[i:i+42]))==set(range(42))
    assert all(int(a)//7!=int(b)//7 for a,b in zip(order,order[1:]))
    assert browser.evaluate("""(async()=>{
      for(let n=0;n<42;n++){
        let image=new Image(); image.src='assets/daily/'+n+'.webp';
        await image.decode();
        if(image.naturalWidth!==1920||image.naturalHeight!==1080)return false;
      }
      return true;
    })()""")
    print('PASS: existing theme migration, same-day reload, both DST changes, midnight, wake, fixed themes, 3 cycles and 42 full-HD assets')


def main():
    with ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(ROOT/'web'))) as server, tempfile.TemporaryDirectory() as profile:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        process=subprocess.Popen(['/usr/bin/chromium','--headless','--no-sandbox','--disable-dev-shm-usage','--disable-gpu',
                                  '--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        browser=None
        try:
            portfile=Path(profile)/'DevToolsActivePort'
            for _ in range(100):
                if portfile.exists():break
                time.sleep(.1)
            port=portfile.read_text().splitlines()[0]
            targets=json.load(urlopen('http://127.0.0.1:'+port+'/json',timeout=5))
            browser=Browser(next(t['webSocketDebuggerUrl'] for t in targets if t['type']=='page'))
            check_daily(browser,'http://127.0.0.1:'+str(server.server_port)+'/index.html')
        finally:
            if browser:browser.ws.close()
            process.terminate()
            process.wait(timeout=10)
            server.shutdown()


if __name__=='__main__':
    main()
