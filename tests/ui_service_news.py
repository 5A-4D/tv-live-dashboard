"""Headless UI integration check with synthetic reports; no live data or credentials."""
from functools import partial
import base64
import io
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
from email.utils import formatdate
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from urllib.request import urlopen

import websocket
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class Browser:
    def __init__(self, url):
        self.ws = websocket.create_connection(url, timeout=10, suppress_origin=True)
        self.ident = 0

    def call(self, method, params=None):
        self.ident += 1
        self.ws.send(json.dumps({'id': self.ident, 'method': method, 'params': params or {}}))
        while True:
            reply = json.loads(self.ws.recv())
            if reply.get('id') == self.ident:
                assert 'error' not in reply, 'Browser command failed'
                return reply.get('result', {})

    def evaluate(self, expression):
        result = self.call('Runtime.evaluate', {'expression': expression, 'returnByValue': True, 'awaitPromise': True})
        assert 'exceptionDetails' not in result, result.get('exceptionDetails', {}).get('exception', {}).get('description', 'JavaScript exception during UI check')
        return result.get('result', {}).get('value')

    def check(self, expression):
        assert self.evaluate(expression), expression

    def ready(self):
        for _ in range(100):
            if self.evaluate("document.readyState==='complete' && typeof window.receiveSnapshot==='function'"):
                return
            time.sleep(.1)
        raise AssertionError('Dashboard did not load')


def main():
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(ROOT / 'web')))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(prefix='service-news-') as profile:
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
            browser.call('Emulation.setDeviceMetricsOverride', {'width': 960, 'height': 540, 'deviceScaleFactor': 2, 'mobile': False})
            browser.call('Page.addScriptToEvaluateOnNewDocument', {'source': "window.uiErrors=[];window.audioCalls=0;window.addEventListener('error',e=>uiErrors.push(e.message));window.Audio=window.AudioContext=window.webkitAudioContext=function(){audioCalls++;throw Error('Unexpected audio');};"})
            browser.call('Page.navigate', {'url': 'http://127.0.0.1:' + str(server.server_address[1]) + '/index.html'})
            browser.ready()
            browser.evaluate("window.testNow=Date.now();Date.now=()=>window.testNow;localStorage.setItem('hal-dim','off');window.pulses=0;document.getElementById('breakingFlash').addEventListener('animationstart',()=>pulses++)")
            now = browser.evaluate('Date.now()/1000')
            snapshot = {'collected_at': now, 'feed_stale': False, 'alerts': [{'severity': 'critical', 'message': 'Routine warning'}],
                        'outages': {'checked_at': now, 'items': [], 'unavailable_sources': []},
                        'news': {'checked_at': now, 'items': [dict(source=topic,title=topic+' headline',checked_at=now,breaking=False) for topic in ('World','US','Business','Health','Sport','Culture','Technology')], 'unavailable_sources': []}}
            thumbnail = io.BytesIO()
            Image.new('RGB', (160, 100), '#7799aa').save(thumbnail, format='JPEG')
            picture = 'data:image/jpeg;base64,' + base64.b64encode(thumbnail.getvalue()).decode()
            snapshot['news']['items'][0]['image'] = picture
            snapshot['news']['items'][1]['image'] = 'https://untrusted.example/external.jpg'
            snapshot['news']['items'][2]['image'] = 'data:image/jpeg;base64,AAAA'

            def send(connected=True):
                browser.evaluate('window.receiveSnapshot(' + json.dumps(json.dumps(snapshot)) + ',' + str(connected).lower() + ')')

            def check(expression):
                browser.check(expression)

            def next_window():
                browser.evaluate('window.testNow+=13000')

            outage = {'source': 'Example service', 'title': 'Cloud service outage', 'status': 'Investigating',
                      'url': 'https://status.example.com/incident/1', 'checked_at': now, 'severity': 'warning'}
            snapshot['outages']['items'] = [outage]
            send()
            check("!document.getElementById('alertMessage') && !document.querySelector('main > footer') && !document.getElementById('breakingButton') && !document.getElementById('newsStatus')")
            check("!document.querySelector('.breaking-story') && !document.getElementById('breakingFlash').classList.contains('pulse')")
            check("document.querySelectorAll('.headline').length===4 && !document.getElementById('newsPreview').textContent.includes('Cloud service outage')")
            browser.evaluate("Promise.all(Array.from(document.querySelectorAll('.story-thumbnail')).map(i=>i.decode().catch(()=>{})))")
            check("document.querySelectorAll('#newsPreview .story-thumbnail').length===1 && document.querySelector('.story-thumbnail').naturalWidth===160 && !document.querySelector('img[src^=http]')")
            browser.evaluate('new Promise(resolve=>setTimeout(resolve,300))')
            browser.evaluate("window.normalPanelStyle=(()=>{const s=getComputedStyle(document.getElementById('newsPanel'));return [s.borderTopColor,s.backgroundColor,s.boxShadow].join('|')})()")
            item = dict(source='NPR National', title='Hurricane makes landfall and forces evacuations', url='https://news.example.com/world',
                        published_at=now, checked_at=now, breaking=True, image=picture)
            snapshot['news']['items'].insert(0, item)
            send()
            check("document.querySelectorAll('.headline').length===4 && document.querySelectorAll('.headline.breaking-story').length===1")
            check("document.getElementById('breakingFlash').classList.contains('pulse') && !document.getElementById('newsPanel').classList.contains('breaking-active')")
            check("(()=>{const s=getComputedStyle(document.getElementById('newsPanel'));return [s.borderTopColor,s.backgroundColor,s.boxShadow].join('|')===normalPanelStyle})()")
            check("document.querySelector('.breaking-story .headline-source').textContent.includes('BREAKING') && document.activeElement.id==='firstApp'")
            browser.evaluate('new Promise(resolve=>setTimeout(resolve,1400))')
            check("pulses===1 && !document.getElementById('breakingFlash').classList.contains('pulse') && getComputedStyle(document.getElementById('breakingFlash')).opacity==='0'")
            next_window()
            send()
            check("!document.getElementById('breakingFlash').classList.contains('pulse')")
            second = dict(item, title='Earthquake M 4.5 — Second California event', url='https://news.example.com/world/2')
            snapshot['news']['items'].insert(0, second)
            snapshot['news']['unavailable_sources'] = ['NPR National']
            send()
            check("document.querySelector('.breaking-story .headline-source').textContent.includes('SAVED') && !document.getElementById('breakingFlash').classList.contains('pulse')")
            snapshot['news']['unavailable_sources'] = []
            send(False)
            check("!document.getElementById('breakingFlash').classList.contains('pulse')")
            check("document.querySelectorAll('#newsPreview .story-thumbnail').length>=1")
            browser.evaluate('window.halVisibility(false)')
            send()
            check("!document.getElementById('breakingFlash').classList.contains('pulse')")
            browser.evaluate('window.halVisibility(true)')
            send()
            check("document.getElementById('breakingFlash').classList.contains('pulse') && document.querySelector('.breaking-story h3').textContent.includes('Second California event')")
            browser.evaluate('new Promise(resolve=>setTimeout(resolve,1400))')
            check('pulses===2')
            browser.call('Page.reload')
            browser.ready()
            send()
            check("!document.getElementById('breakingFlash').classList.contains('pulse')")
            snapshot['news']['items'] = [dict(item, title='Earthquake M 5.0 — Stale event', checked_at=now-901)]
            send()
            check("document.querySelector('.breaking-story .headline-source').textContent.includes('SAVED') && !document.getElementById('breakingFlash').classList.contains('pulse')")
            snapshot['news']['items'] = [dict(item, checked_at=now-3601)]
            send()
            check("!document.querySelector('.headline.breaking-story')")
            snapshot['news']['items'] = [item] + [dict(source=topic,title=topic+' headline',checked_at=now,breaking=False) for topic in ('Business','Sport','Health','Technology')]
            send()
            browser.evaluate("document.getElementById('newsButton').click()")
            check("document.getElementById('overlayTitle').textContent==='Headlines' && document.activeElement.classList.contains('reminder-file') && document.getElementById('overlayContent').textContent.includes('Business headline') && document.getElementById('overlayContent').textContent.includes('Sport headline') && !document.getElementById('overlayContent').textContent.includes('Cloud service outage')")
            check("document.querySelector('.news-list-item .story-thumbnail')!==null")
            browser.evaluate("window.halKey('back');document.getElementById('firstApp').focus();window.halKey('right')")
            check("document.activeElement.getAttribute('data-package')==='com.google.android.youtube.tv'")
            for theme in ('winter', ''):
                browser.evaluate('document.body.className=' + json.dumps(theme))
                check('document.documentElement.scrollHeight<=innerHeight && document.documentElement.scrollWidth<=innerWidth')
                check("getComputedStyle(document.querySelector('.headline.breaking-story')).borderLeftColor==='rgb(255, 208, 138)' && getComputedStyle(document.getElementById('newsPanel')).borderTopColor!=='rgb(255, 208, 138)'")
            browser.call('Emulation.setEmulatedMedia', {'features': [{'name': 'prefers-reduced-motion', 'value': 'reduce'}]})
            snapshot['news']['items'].insert(0,dict(item,title='Earthquake M 5.0 — Reduced motion event'))
            send()
            check("getComputedStyle(document.getElementById('breakingFlash')).animationName==='none' && document.querySelector('.headline.breaking-story') && !document.getElementById('newsPanel').classList.contains('breaking-active')")
            check("document.querySelector('.headline.breaking-story h3').textContent.includes('Reduced motion event')")
            # Exercise a major global quake through the real RSS selector and UI.
            browser.call('Emulation.setEmulatedMedia', {'features': [{'name': 'prefers-reduced-motion', 'value': 'no-preference'}]})
            browser.evaluate("window.halVisibility(false);window.halVisibility(true);window.quakeNow=Date.now()+40000;Date.now=()=>quakeNow;window.quakePulses=0;document.getElementById('breakingFlash').addEventListener('animationstart',()=>quakePulses++)")
            quake_now = browser.evaluate('Date.now()/1000')
            spec = importlib.util.spec_from_file_location('quake_api', ROOT / 'server/server.py')
            api = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(api)
            body = ('<rss><channel><item><title>Earthquake kills 200 people in Nepal</title><pubDate>'
                    + formatdate(quake_now-7200, usegmt=True) + '</pubDate><link>https://news.example.com/nepal</link></item></channel></rss>')
            selected = api.select_news('BBC World', body.encode(), quake_now)
            snapshot.update(collected_at=quake_now)
            snapshot['news'].update(checked_at=quake_now, items=selected)
            send()
            check("document.querySelector('.headline.breaking-story h3').textContent.includes('Earthquake kills 200') && document.getElementById('breakingFlash').classList.contains('pulse')")
            check("document.querySelector('.headline-source').textContent.includes('2h 0m ago') && !document.getElementById('newsPanel').classList.contains('breaking-active')")
            browser.evaluate('new Promise(resolve=>setTimeout(resolve,1400))')
            check('quakePulses===1')
            browser.evaluate('window.quakeNow+=13000')
            selected[0]['title'] = 'Earthquake kills 250 people in Nepal'
            send()
            check("!document.getElementById('breakingFlash').classList.contains('pulse') && quakePulses===1")
            browser.call('Page.reload')
            browser.ready()
            # Restore the deterministic clock after reload; retain localStorage event identities.
            browser.evaluate('Date.now=()=>' + str(quake_now*1000))
            send()
            check("document.querySelector('.headline.breaking-story') && !document.getElementById('breakingFlash').classList.contains('pulse')")
            # The same full path must work for a non-earthquake headline from an ordinary news source.
            browser.evaluate('Date.now=()=>' + str((quake_now+13)*1000))
            body = ('<rss><channel><item><title>Supreme Court strikes down federal law</title><pubDate>'
                    + formatdate(quake_now, usegmt=True) + '</pubDate><link>https://news.example.com/court</link></item></channel></rss>')
            snapshot['news']['items'] = api.select_news('NPR Politics', body.encode(), quake_now)
            send()
            check("document.getElementById('breakingFlash').classList.contains('pulse') && document.querySelector('.headline.breaking-story h3').textContent.includes('Supreme Court')")
            browser.evaluate('new Promise(resolve=>setTimeout(resolve,1400))')

            # Exactly the newest three rotate; entering the top three flashes once,
            # while rotation, repeat polling and title revisions do not flash.
            rotation_now = quake_now + 60
            browser.evaluate('window.rotationNow='+str(rotation_now*1000)+';Date.now=()=>rotationNow;window.rotationPulses=0;document.getElementById("breakingFlash").addEventListener("animationstart",()=>rotationPulses++)')
            rotation_items = [dict(id='rotation-'+str(i), title='Breaking story '+str(i), source='NPR National',
                published_at=rotation_now-60*(i+1), checked_at=rotation_now, breaking=True,
                breaking_until=rotation_now+3600, breaking_priority=9 if i==3 else 2) for i in range(4)]
            snapshot['collected_at'] = rotation_now
            snapshot['news'].update(checked_at=rotation_now, items=rotation_items)
            send()
            check("document.querySelector('.breaking-story h3').textContent==='Breaking story 0' && document.getElementById('breakingFlash').classList.contains('pulse')")
            browser.evaluate('new Promise(resolve=>setTimeout(resolve,1400))')
            check('rotationPulses===1')
            rotated = set()
            for _ in range(3):
                browser.evaluate('rotationNow+=12000')
                send()
                rotated.add(browser.evaluate("document.querySelector('.breaking-story h3').textContent"))
                check("!document.getElementById('breakingFlash').classList.contains('pulse') && rotationPulses===1")
            assert rotated == {'Breaking story 0', 'Breaking story 1', 'Breaking story 2'}, rotated
            browser.evaluate("document.getElementById('newsButton').click()")
            check("document.getElementById('overlayContent').textContent.includes('Breaking story 3')")
            browser.evaluate("window.halKey('back')")
            rotation_items[3]['published_at'] = rotation_now + 35
            send()
            check("document.querySelector('.breaking-story h3').textContent==='Breaking story 3' && document.getElementById('breakingFlash').classList.contains('pulse')")
            browser.evaluate('new Promise(resolve=>setTimeout(resolve,1400))')
            check('rotationPulses===2')
            rotation_items[3]['title'] = 'Breaking story 3 updated'
            browser.evaluate('rotationNow+=13000')
            send()
            check("!document.getElementById('breakingFlash').classList.contains('pulse') && rotationPulses===2")
            check("audioCalls===0 && !document.querySelector('audio,video') && uiErrors.length===0")
            print('PASS: newest three breaking stories rotate; new additions flash once; polling/rotation/title updates/restarts do not reflash; major-global-quake RSS selection; full More list; offline/stale/background suppression; reduced motion; no audio')

        finally:
            if browser:
                browser.ws.close()
            process.terminate()
            process.wait(timeout=10)
            server.shutdown()


if __name__ == '__main__':
    main()
