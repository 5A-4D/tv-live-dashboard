"""Check no-click news facts, cached question filtering and TV layout using synthetic data."""
import base64
from datetime import datetime
from zoneinfo import ZoneInfo
import io
from functools import partial
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from urllib.request import urlopen

from PIL import Image

from ui_service_news import Browser, Handler

ROOT = Path(__file__).resolve().parents[1]


def main():
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(ROOT / 'web')))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(prefix='news-glance-') as profile:
        process = subprocess.Popen([
            '/usr/bin/chromium', '--headless', '--no-sandbox', '--disable-dev-shm-usage',
            '--disable-gpu', '--remote-debugging-port=0', '--user-data-dir=' + profile, 'about:blank'
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        browser = None
        try:
            portfile = Path(profile) / 'DevToolsActivePort'
            for _ in range(100):
                if portfile.exists():
                    break
                time.sleep(.1)
            port = portfile.read_text().splitlines()[0]
            targets = json.load(urlopen('http://127.0.0.1:' + port + '/json', timeout=5))
            browser = Browser(next(t['webSocketDebuggerUrl'] for t in targets if t['type'] == 'page'))
            browser.call('Page.enable')
            browser.call('Page.addScriptToEvaluateOnNewDocument', {'source':
                "const interval=window.setInterval; window.setInterval=(fn,ms,...args)=>{"
                "if(ms===24000){window.advanceNews=fn;return 0;}return interval(fn,ms,...args);};"
                "localStorage.setItem('hal-dim','off');window.uiErrors=[];window.addEventListener('error',e=>uiErrors.push(e.message));"})
            browser.call('Page.navigate', {'url': 'http://127.0.0.1:' + str(server.server_address[1]) + '/index.html'})
            browser.ready()
            now = time.time()
            summary = ('The decision takes effect Friday and applies to all 12 districts. '
                       'Officials confirmed the funding will cover repairs to roads, bridges and water systems in communities affected by the recent storms.')
            items = [dict(id='glance-'+str(i), source='NPR National', title=title,
                          summary=summary, checked_at=now, published_at=now, breaking=False)
                     for i, title in enumerate((
                         'Congress approves funding for repairs to roads and bridges after major storms across the region',
                         'FDA recalls three brands of spinach sold in 12 states',
                         'Federal Reserve cuts its benchmark interest rate by a quarter point',
                         'New international agreement expands funding for clean energy projects in developing countries'))]
            picture = io.BytesIO()
            Image.new('RGB', (160, 100), '#7799aa').save(picture, format='JPEG')
            items[0]['image'] = 'data:image/jpeg;base64,' + base64.b64encode(picture.getvalue()).decode()
            items[0].update(breaking=True, breaking_until=now+3600)
            items[:0] = [dict(title=title, source='NPR National', summary='Click here.', checked_at=now,
                             published_at=now, breaking=True)
                          for title in ('Will rates rise?', 'What happens next？', 'Here’s what you need to know')]
            snapshot = {'collected_at': now, 'feed_stale': False,
                        'reminders': {'available': True, 'unfinished': 6, 'completed': 1,
                                      'raw': '\n'.join('[ ] 2 Reminder '+str(i+1) for i in range(6))+'\n[x] Archived reminder',
                                      'items': [dict(text='Reminder '+str(i+1), priority=2, done=False) for i in range(6)]+
                                               [dict(text='Archived reminder', priority=None, done=True)]},
                        'weather': {'available': True, 'checked_at': now, 'observed_at': now,
                                    'location': 'Lakeview', 'temperature': 61, 'code': 3,
                                    'feels_like': 59, 'wind_mph': 8, 'high': 63, 'low': 55, 'rain_chance': 84},
                        'news': {'checked_at': now, 'items': items, 'unavailable_sources': []}}
            today=datetime.fromtimestamp(now,ZoneInfo('UTC')).date().isoformat()
            snapshot.update(host={'uptime_seconds':100000,'cpu_percent':50,'ram_used_gib':12.5,'ram_total_gib':16,
                'storage':[dict(label='Server system',free_bytes=950*1073741824)],'down_mbps':330,'up_mbps':125},
                portfolio=dict(available=True,equity=10025.50,start=10000,realized=35,unrealized=-9.50,
                               checked_at=now,max_age=180,open=1,trades=2,pending=3,state='running'),
                services=[dict(id=key, online=True, label=key) for key in ('hal-discord','jellyfin')],
                hal={'ready':True,'activity':{'state':'idle','last_success_at':now-40}},
                work={'available':True,'checked_at':now,'days':[dict(date=today,working=True,start=now-7200,end=now+19800,busy=[])]},
                codex={'available':True,'checked_at':now,'windows':[dict(window_minutes=m,used_percent=used,resets_at=now+m*60) for m,used in ((300,25),(10080,64))]})
            for width, height in ((960, 540), (1920, 1080)):
                browser.call('Emulation.setDeviceMetricsOverride', {'width': width, 'height': height, 'deviceScaleFactor': 1, 'mobile': False})
                for connected in (True, False):
                    browser.evaluate('window.receiveSnapshot(' + json.dumps(json.dumps(snapshot)) + ',' + str(connected).lower() + ')')
                    browser.check("document.querySelector('.panels .panel:nth-child(4) #portfolioButton') && document.querySelector('.portfolio-value').textContent==='$10,025.50'")
                    browser.check("document.querySelector('.portfolio-change.gain').textContent.includes('+$25.50')")
                    browser.check("document.querySelector('.portfolio-pending strong').textContent==='3' && document.querySelector('.portfolio-executed strong').textContent==='2'")
                    browser.check("document.querySelector('.portfolio-state').textContent===" + json.dumps("Running" if connected else "Offline · saved"))
                    browser.check("Array.from(document.querySelectorAll('.stat b,.portfolio-value,.portfolio-change')).every(n=>n.scrollWidth<=n.clientWidth+1)")
                    browser.check("document.querySelectorAll('#newsPreview .headline-summary').length===4 && document.getElementById('overlay').hidden")
                    browser.check("!/[?？]/.test(document.getElementById('newsPreview').textContent) && document.querySelectorAll('#newsPreview .breaking-story').length===1")
                    browser.check("document.querySelectorAll('#newsPreview .story-thumbnail').length===1")
                    browser.check("document.documentElement.scrollHeight<=innerHeight && document.documentElement.scrollWidth<=innerWidth")
                    browser.check("Array.from(document.querySelectorAll('#reminderPreview .priority')).every(p=>p.textContent==='2' && getComputedStyle(p).color!=='rgba(0, 0, 0, 0)' && p.getBoundingClientRect().width>=12 && p.getBoundingClientRect().width+1>=p.scrollWidth)")
                    browser.check("document.querySelectorAll('#reminderPreview .reminder-row').length===6 && !document.getElementById('reminderPreview').textContent.includes('Archived reminder')")
                    browser.check("(()=>{const preview=document.getElementById('reminderPreview'),p=preview.getBoundingClientRect(),rows=Array.from(preview.children);return rows.every(row=>{const r=row.getBoundingClientRect();return r.top>=p.top-1&&r.bottom<=p.bottom+1&&Array.from(row.children).every(c=>{const b=c.getBoundingClientRect();return b.top>=r.top-1&&b.bottom<=r.bottom+1})})&&Math.abs(rows[rows.length-1].getBoundingClientRect().bottom-p.bottom)<2})()")
                    browser.check("document.querySelectorAll('.weather-current').length===1 && document.getElementById('weatherTemp').textContent==='61°F' && !document.getElementById('weatherForecast')")
                    browser.check("(()=>{const box=s=>document.querySelector(s).getBoundingClientRect(), date=box('#date'),clock=box('.clock'),weather=box('.weather');return Math.abs(date.left-weather.left)<2&&date.top>=weather.bottom&&clock.right<weather.left&&clock.left<=innerWidth*.032})()")
                    browser.check("!document.querySelector('#greeting,.text-button') && document.querySelectorAll('.panel-title[data-nav]').length===5")
                    browser.check("document.querySelector('.services-panel #linkBadge') && document.querySelector('.services-panel #freshness') && document.querySelector('.codex-panel #usageFreshness')!==null")
                    browser.check("Array.from(document.querySelectorAll('.panels .panel')).every(p=>p.scrollHeight<=p.clientHeight+1 && p.scrollWidth<=p.clientWidth+1 && p.clientHeight<innerHeight*.26)")
                    browser.check("document.querySelectorAll('.usage-bar').length===1 && document.querySelector('.usage-fill').style.width==='36%' && document.querySelector('#codexPreview').textContent.includes('36% left') && document.querySelector('#codexFivePreview')===null && document.querySelector('.work-timeline')!==null")
                    browser.check("""(()=>{
                        const box=s=>document.querySelector(s).getBoundingClientRect();
                        const panels=box('.panels'), apps=box('.apps'), quota=box('.codex-panel'), bar=box('.usage-bar');
                        return panels.top>box('#network').bottom && apps.top>panels.bottom &&
                            quota.top>apps.bottom && bar.top>quota.top && bar.bottom<=innerHeight*.97 &&
                            bar.left===apps.left && bar.right===panels.right && bar.right<box('#newsPanel').left &&
                            getComputedStyle(document.querySelector('.codex-panel')).backgroundColor==='rgba(0, 0, 0, 0)';
                    })()""")
                    browser.check("(()=>{const home=document.getElementById('home'),news=document.getElementById('newsPanel').getBoundingClientRect(),style=getComputedStyle(home),panels=document.querySelector('.panels').getBoundingClientRect();return document.getElementById('newsPanel').parentElement===home&&Math.abs(news.top-parseFloat(style.paddingTop))<2&&Math.abs(news.bottom-(innerHeight-parseFloat(style.paddingBottom)))<2&&news.left>=panels.right+8})()")
                    browser.check("Array.from(document.querySelectorAll('.header,.hero,.apps,.panels')).every(node=>{const a=node.getBoundingClientRect(),b=document.getElementById('newsPanel').getBoundingClientRect();return a.right<=b.left&&a.top>=0&&a.bottom<=innerHeight})")
                    browser.check("Array.from(document.querySelectorAll('.headline')).every(row=>{const r=row.getBoundingClientRect();return Array.from(row.children).every(c=>{const b=c.getBoundingClientRect();return b.top>=r.top-1&&b.bottom<=r.bottom+1})})")
                    browser.check("Array.from(document.querySelectorAll('#newsPreview .headline-summary')).every(summary=>summary.clientHeight>=parseFloat(getComputedStyle(summary).lineHeight)*1.9 && summary.clientHeight<innerHeight*.08)")
                    browser.check("document.getElementById('newsPreview').textContent.includes('all 12 districts')")
                browser.evaluate("document.getElementById('newsButton').click()")
                browser.check("document.querySelectorAll('.news-list-item .headline-summary').length===4 && document.getElementById('overlayContent').textContent.includes('recent storms.') && !document.getElementById('overlayContent').textContent.includes('https://')")
                browser.evaluate("window.halKey('back')")
                browser.evaluate("document.getElementById('remindersButton').click()")
                browser.check("document.querySelector('.reminder-file').textContent.includes('[x] Archived reminder') && document.querySelector('.reminder-file').textContent.includes('[ ] 2 Reminder 6')")
                browser.evaluate("window.halKey('back')")
                browser.evaluate("document.getElementById('weatherButton').click()")
                browser.check("document.getElementById('overlayContent').textContent.includes('Precipitation chance 84%') && document.getElementById('overlayContent').textContent.includes('Open-Meteo')")
                browser.evaluate("window.halKey('back')")
                for keys, expected in ((['up','right'],'workButton'),(['up','right','right'],'servicesButton'),(['up','right','right','right'],'portfolioButton'),(['up','up'],'weatherButton'),(['up','up','right','right'],'settingsButton')):
                    browser.evaluate("document.getElementById('firstApp').focus()")
                    for key in keys:
                        browser.evaluate("halKey("+json.dumps(key)+")")
                    browser.check("document.activeElement.id==="+json.dumps(expected))
                    browser.evaluate("halKey('ok')")
                    browser.check("!document.getElementById('overlay').hidden")
                    browser.evaluate("halKey('back')")
                    browser.check("document.activeElement.id==="+json.dumps(expected))
                browser.evaluate("document.getElementById('newsButton').focus();halKey('left');halKey('down')")
                browser.check("document.activeElement===document.querySelectorAll('.app-tile')[3]")
                browser.evaluate("halKey('up');halKey('ok')")
                browser.check("document.getElementById('overlayTitle').textContent==='Paper portfolio' && document.getElementById('overlayContent').textContent.includes('-$9.50')")
                browser.check("['3 pending','2 executed'].every(t=>document.getElementById('overlayContent').textContent.includes(t))")
                browser.evaluate("halKey('back');halKey('right')")
                browser.check("document.activeElement.id==='newsButton'")
                browser.evaluate("document.getElementById('settingsButton').focus();window.halKey('left')")
                browser.check("document.activeElement.id==='newsButton'")
                browser.evaluate("window.halKey('ok')")
                browser.check("document.getElementById('overlayTitle').textContent==='Headlines'")
                browser.evaluate("window.halKey('back')")
            for pending, expected in ((0, '0'), (None, '—')):
                saved = dict(snapshot['portfolio'], trades=0, open=0, pending=pending)
                if pending is None:
                    del saved['pending']
                browser.evaluate('window.receiveSnapshot(' + json.dumps(json.dumps(dict(snapshot,portfolio=saved))) + ',false)')
                browser.check("document.querySelector('.portfolio-executed strong').textContent==='0'")
                browser.check("document.querySelector('.portfolio-pending strong').textContent===" + json.dumps(expected))
            browser.evaluate("""window.agentBatch=['Server','Laptop','Desktop'].map((device,i)=>({
                device,agent:i?'Codex':'HAL',tool:['Web','Tools','Tests'][i],at:Date.now()/1000}));
                HomeNetwork.receive(agentBatch.concat([{...agentBatch[0],tool:'Discord',at:Date.now()/1000-55}]))""")
            browser.check("document.getElementById('activityText').textContent==='Server HAL · Web, Laptop Codex · Tools, Desktop Codex · Tests'")
            browser.evaluate("""window.flowColors=()=>Array.from(document.querySelectorAll('.signal-flow i'),
                dot=>getComputedStyle(dot).backgroundColor)""")
            browser.check("flowColors().includes('rgb(255, 92, 81)') && flowColors().includes('rgb(217, 161, 255)') && flowColors().includes('rgb(101, 232, 248)')")
            browser.evaluate('HomeNetwork.receive(null);HomeNetwork.receive(agentBatch)')
            browser.check("!document.getElementById('activityText').textContent")
            browser.check('uiErrors.length===0')
            (ROOT / 'build').mkdir(exist_ok=True)
            image = browser.call('Page.captureScreenshot', {'format': 'png'})['data']
            (ROOT / 'build/news-glance-preview.png').write_bytes(base64.b64decode(image))
            browser.evaluate("""window.sendLive=(running,signals=[])=>receiveActivity(JSON.stringify({running,signals}));
              window.isLit=s=>document.querySelector(s).classList.contains('running');
              window.litText=()=>document.getElementById('activityText').textContent;
              sendLive(['HAL'])""")
            browser.check("isLit('.lens')&&!isLit('.cx')&&litText().includes('HAL · Intelligence')")
            browser.check("flowColors().every(c=>c==='rgb(255, 92, 81)')")
            browser.evaluate("sendLive(['HAL','Codex'],[{agent:'Codex',device:'Server',tool:'Tests',at:Date.now()/1000}])")
            browser.check("flowColors().includes('rgb(255, 92, 81)') && flowColors().includes('rgb(105, 188, 255)')")
            browser.check("""(()=>{
              const groups=Array.from(document.querySelectorAll('.signal-flow'));
              if(groups.length!==2||groups.some(g=>g.children.length<2))return false;
              const centre=document.querySelector('.lens').getBoundingClientRect().left;
              const directions=groups.map(group=>{
                const dot=group.firstElementChild, animation=dot.getAnimations()[0];
                const timing=animation.effect.getTiming();
                const sample=fraction=>{
                  animation.currentTime=timing.delay+timing.duration*(1+fraction);
                  return dot.getBoundingClientRect().left;
                };
                return [sample(.15),sample(.75)];
              });
              window.flowDots=groups.map(g=>g.firstElementChild);
              window.flowTimes=flowDots.map(d=>d.getAnimations()[0].currentTime);
              return directions.some(([a,b])=>b<a&&a<centre)&&directions.some(([a,b])=>b>a&&a>centre);
            })()""")
            time.sleep(3.5)
            browser.evaluate("sendLive(['HAL','Codex']);receiveNetworkError()")
            time.sleep(3.3)
            browser.check("isLit('.lens')&&isLit('.cx')&&litText().includes('Codex · Tests')&&litText().includes('HAL · Intelligence')")
            browser.check("flowDots.every((d,i)=>d.isConnected&&d.getAnimations()[0].currentTime>flowTimes[i]+5500)")
            browser.evaluate("sendLive(['Codex'])")
            time.sleep(.8)
            browser.check("!isLit('.lens')&&isLit('.cx')&&litText().includes('HAL · Intelligence')&&parseFloat(getComputedStyle(document.querySelector('.lens'),'::before').opacity)>0")
            browser.check("Array.from(document.querySelectorAll('.signal-flow')).some(g=>Number(g.style.opacity)>0&&Number(g.style.opacity)<1)")
            time.sleep(2.2)
            browser.check("""(()=>{
              const [fading,active]=flowDots.map(dot=>Number(dot.parentElement.style.opacity)).sort((a,b)=>a-b);
              return fading > .4 && fading < .6 && active===1;
            })()""")
            browser.check("getComputedStyle(document.querySelector('.lens'),'::before').transitionDuration==='6s'")
            time.sleep(3.3)
            browser.check("document.querySelectorAll('.signal-flow').length===1")
            browser.call('Emulation.setEmulatedMedia',{'features':[{'name':'prefers-reduced-motion','value':'reduce'}]})
            time.sleep(.2)
            browser.check("!document.querySelector('.signal-flow')&&isLit('.cx')")
            browser.call('Emulation.setEmulatedMedia',{'features':[{'name':'prefers-reduced-motion','value':'no-preference'}]})
            time.sleep(.2)
            browser.check("!!document.querySelector('.signal-flow')")
            browser.check("!litText().includes('HAL')&&litText().includes('Codex · Tests')")
            browser.evaluate("sendLive([])")
            time.sleep(6.3)
            browser.check("!isLit('.cx')&&!litText()&&!document.querySelector('.signal-flow')&&uiErrors.length===0")
            print('PASS: independent agent glows, sustained outward flow, reduced motion, fade and cleanup')
            # Drive the real rotation callback. Pause halfway to measure actual DOM motion.
            browser.evaluate("window.showFeed=items=>receiveSnapshot(JSON.stringify({collected_at:Date.now()/1000,"
                             "news:{checked_at:Date.now()/1000,items}}),true);window.feed="+json.dumps(items[3:])+";showFeed(feed)")
            browser.check("""(()=>{
                const preview=document.querySelector('#newsPreview'), pinned=preview.firstElementChild,
                      viewport=preview.querySelector('.news-window'),track=viewport.firstElementChild;
                const top=n=>n.getBoundingClientRect().top, pinTop=top(pinned), y=top(track), h=track.children[0].offsetHeight;
                window.initial=track.firstElementChild.querySelector('h3').textContent;
                advanceNews();
                const motion=track.getAnimations()[0];
                if(!motion)return false;
                motion.pause();motion.currentTime=motion.effect.getTiming().duration/2;
                showFeed(feed);
                window.stepMotion=motion;
                return pinned.matches('.breaking-story') && pinned===preview.firstElementChild && top(pinned)===pinTop
                    && getComputedStyle(viewport).overflow==='hidden' && top(viewport)>=pinned.getBoundingClientRect().bottom-1
                    && top(track)<y-1 && top(track)>y-h && track.isConnected && track.children.length===4;
            })()""")
            browser.evaluate('stepMotion.finish()')
            for _ in range(50):
                if browser.evaluate("document.querySelector('.news-track').children.length===3"):
                    break
                time.sleep(.02)
            browser.check("""(()=>{
                const track=document.querySelector('.news-track');
                return track.children.length===3 && track.lastElementChild.querySelector('h3').textContent===initial
                    && Math.abs(track.getBoundingClientRect().top-track.parentElement.getBoundingClientRect().top)<1;
            })()""")
            browser.evaluate("showFeed(feed.map(i=>({...i,breaking:false})));advanceNews()")
            browser.check("!document.querySelector('#newsPreview .breaking-story') && document.querySelector('.news-track').getAnimations().length===1")
            browser.evaluate("showFeed(feed)")
            browser.check("document.querySelector('#newsPreview').firstElementChild.matches('.breaking-story') && document.querySelectorAll('.headline').length===4")
            browser.call('Emulation.setEmulatedMedia', {'features':[{'name':'prefers-reduced-motion','value':'reduce'}]})
            browser.check("(()=>{const t=document.querySelector('.news-track h3').textContent;advanceNews();return document.querySelector('.news-track h3').textContent!==t && !document.querySelector('.news-track').getAnimations().length})()")
            browser.check('uiErrors.length===0')
            print('PASS: smooth one-row motion, clipped viewport, pinned breaking row, concurrent feed refresh, wrap and reduced motion')
            print('PASS: four articles in full-height news column, readable summaries online/offline, screen bounds, remote navigation to Headlines, question filtering, archive, no UI errors')
        finally:
            if browser:
                browser.ws.close()
            process.terminate()
            process.wait(timeout=10)
            server.shutdown()
            server.server_close()


if __name__ == '__main__':
    main()
