"""Private TV dashboard API and a separate, narrowly scoped phone signal receiver."""
import concurrent.futures
import base64
from datetime import datetime
from email.utils import parsedate_to_datetime
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import html
from html.parser import HTMLParser
import io
import json
import math
import os
from pathlib import Path
import re
import threading
import time
import unicodedata
import urllib.request
from urllib.parse import urlencode, urlsplit
import xml.etree.ElementTree as ET
from PIL import Image, ImageOps

FEED = Path(os.getenv('FEED_PATH', '/feed/snapshot.json'))
TOKEN_PATH = Path(os.getenv('TOKEN_PATH', '/run/secrets/dashboard_token'))
TEAMS_CONFIG = Path(os.getenv('TEAMS_CONFIG_PATH', '/run/secrets/teams_receiver.json'))
TEAMS_STATE = Path(os.getenv('TEAMS_STATE_PATH', '/signals/teams.json'))
TEAMS_LOCK = threading.Lock()
ALLOWED_CLIENTS = frozenset(os.getenv('ALLOWED_CLIENTS', '192.0.2.20,192.0.2.10').split(','))
NEWS_FEEDS = (
    ('NPR National', 'https://feeds.npr.org/1003/rss.xml'),
    ('NPR Politics', 'https://feeds.npr.org/1014/rss.xml'),
    ('BBC US & Canada', 'https://feeds.bbci.co.uk/news/world/us_and_canada/rss.xml'),
    ('CBS News US', 'https://www.cbsnews.com/latest/rss/us'),
    ('NBC Politics', 'https://feeds.nbcnews.com/nbcnews/public/politics'),
    ('New York Times US', 'https://rss.nytimes.com/services/xml/rss/nyt/US.xml'),
    ('Guardian US', 'https://www.theguardian.com/us-news/rss'),
    ('NPR Business', 'https://feeds.npr.org/1006/rss.xml'),
    ('NPR Science', 'https://feeds.npr.org/1007/rss.xml'),
    ('NPR Health', 'https://feeds.npr.org/1128/rss.xml'),
    ('NPR Culture', 'https://feeds.npr.org/1008/rss.xml'),
    ('NPR Sports', 'https://feeds.npr.org/1055/rss.xml'),
    ('Ars Technica', 'https://feeds.arstechnica.com/arstechnica/index'),
    ('BBC World', 'https://feeds.bbci.co.uk/news/world/rss.xml'),
)
NEWS = {'checked_at': None, 'items': [], 'unavailable_sources': []}
WEATHER = {'available': False, 'checked_at': None, 'location': 'Lakeview', 'unit': '°F'}
# Public provider status only; these requests never use the private calendar feed.
OUTAGE_SOURCES = (
    ('Microsoft 365', 'https://status.cloud.microsoft/api/posts/mac', 'microsoft', 'https://status.cloud.microsoft/'),
    ('Azure', 'https://status.cloud.microsoft/api/posts/azure', 'microsoft', 'https://status.cloud.microsoft/'),
    ('OpenAI', 'https://status.openai.com/history.rss', 'rss', 'https://status.openai.com/'),
    ('Discord', 'https://discordstatus.com/api/v2/incidents/unresolved.json', 'statuspage', 'https://discordstatus.com/'),
    ('Tailscale', 'https://status.tailscale.com/history.rss', 'rss', 'https://status.tailscale.com/'),
    ('Cloudflare', 'https://www.cloudflarestatus.com/api/v2/incidents/unresolved.json', 'statuspage', 'https://www.cloudflarestatus.com/'),
)
OUTAGES = {'checked_at': None, 'items': [], 'unavailable_sources': [], 'source_count': len(OUTAGE_SOURCES)}
LOCK = threading.Lock()
IMAGE_LOCK = threading.Lock()
IMAGE_CACHE = {}
IMAGE_HOSTS = frozenset(('npr.brightspotcdn.com', 'media.npr.org', 'ichef.bbci.co.uk',
                         'assets2.cbsnewsstatic.com', 'media-cldnry.s-nbcnews.com',
                         'static01.nyt.com', 'i.guim.co.uk',
                         'cdn.arstechnica.net', 'earthquake.usgs.gov'))


def trusted_image_url(url):
    if not isinstance(url, str) or len(url) > 4096:
        return False
    try:
        parts = urlsplit(url)
        return (parts.scheme == 'https' and parts.hostname in IMAGE_HOSTS and parts.port in (None, 443)
                and not parts.username and not parts.password and '/tracking/' not in parts.path)
    except ValueError:
        return False


class ImageRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, newurl):
        if not trusted_image_url(newurl):
            raise ValueError('Untrusted image redirect')
        return super().redirect_request(request, response, code, message, headers, newurl)


def read_image_asset(url, limit=500_000):
    if not trusted_image_url(url):
        raise ValueError('Untrusted image source')
    request = urllib.request.Request(url, headers={'User-Agent': 'HALHome/0.1 (personal news thumbnails)'})
    with urllib.request.build_opener(ImageRedirects()).open(request, timeout=4) as response:
        body = response.read(limit + 1)
    if len(body) > limit:
        raise ValueError('Image asset too large')
    return body


class FeedImages(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        if tag == 'img':
            attrs = dict(attrs)
            if attrs.get('src'):
                self.urls.append(attrs['src'])


def rss_image_url(item):
    media = '{http://search.yahoo.com/mrss/}'
    candidates = [node.get('url') for node in item.iter(media + 'thumbnail')]
    candidates += [node.get('url') for node in item.iter(media + 'content')
                   if node.get('medium') == 'image' or (node.get('type') or '').startswith('image/')]
    # CBS uses an item-level image. Guardian photos carry a width but no MIME type.
    candidates.append(item.findtext('image'))
    candidates += [node.get('url') for node in item.iter(media + 'content')
                   if (node.get('url') or '').startswith('https://i.guim.co.uk/') and node.get('width') == '460']
    candidates += [node.get('url') for node in item.findall('enclosure') if (node.get('type') or '').startswith('image/')]
    parser = FeedImages()
    parser.feed(item.findtext('{http://purl.org/rss/1.0/modules/content/}encoded') or item.findtext('description') or '')
    candidates += parser.urls
    for url in candidates:
        if not trusted_image_url(url):
            continue
        if urlsplit(url).hostname == 'npr.brightspotcdn.com':
            url = re.sub(r'/resize/[^/]+/', '/resize/240x160/', url)
            url = re.sub(r'/quality/\d+/', '/quality/65/', url)
        return url
    return None


def thumbnail_jpeg(body, is_map=False):
    with Image.open(io.BytesIO(body)) as source:
        if source.format not in ('JPEG', 'PNG', 'WEBP') or min(source.size) < 40 or source.width*source.height > 4_000_000:
            raise ValueError('Unsupported thumbnail image')
        source.seek(0)
        image = ImageOps.exif_transpose(source).convert('RGB')
        if is_map:
            small = ImageOps.contain(image, (160, 100), Image.Resampling.LANCZOS)
            image = Image.new('RGB', (160, 100), '#18283a')
            image.paste(small, ((160-small.width)//2, (100-small.height)//2))
        else:
            image = ImageOps.fit(image, (160, 100), Image.Resampling.LANCZOS)
        image.info.clear()
        for quality in (65, 50, 35):
            output = io.BytesIO()
            image.save(output, format='JPEG', quality=quality, optimize=True)
            if output.tell() <= 6000:
                return 'data:image/jpeg;base64,' + base64.b64encode(output.getvalue()).decode('ascii')
    return ''


def story_thumbnail(item):
    key = item.get('image_url') or (item.get('id', '') if item.get('source') == 'USGS Earthquakes' else '')
    if not key:
        return ''
    now = time.time()
    with IMAGE_LOCK:
        cached = IMAGE_CACHE.get(key)
    if cached and now-cached[0] < (21600 if cached[1] else 600):
        return cached[1]
    result = ''
    try:
        url = item.get('image_url')
        is_map = item.get('source') == 'USGS Earthquakes'
        if is_map:
            ident = item.get('id', '').removeprefix('usgs:')
            if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', ident):
                raise ValueError('Invalid earthquake image ID')
            detail = json.loads(read_image_asset('https://earthquake.usgs.gov/earthquakes/feed/v1.0/detail/' + ident + '.geojson', 2_000_000))
            products = detail.get('properties', {}).get('products', {}).get('shakemap', [])
            contents = products[0].get('contents', {}) if products else {}
            url = next((contents[name].get('url') for name in ('download/pin-thumbnail.png', 'download/intensity.jpg') if name in contents), None)
        if url:
            result = thumbnail_jpeg(read_image_asset(url), is_map=is_map)
    except Exception:
        # Missing/broken images never suppress headlines or log publisher payloads.
        pass
    with IMAGE_LOCK:
        if len(IMAGE_CACHE) >= 256:
            IMAGE_CACHE.pop(next(iter(IMAGE_CACHE)))
        IMAGE_CACHE[key] = (now, result)
    return result


def add_news_images(items):
    candidates = [item for item in items if item.get('image_url') or item.get('source') == 'USGS Earthquakes'][:96]
    budget = 350_000  # Keep embedded photos comfortably inside the native 1 MB snapshot limit.
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for item, image in zip(candidates, pool.map(story_thumbnail, candidates)):
            if image and len(image) <= budget:
                item['image'] = image
                budget -= len(image)
    return items

def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)

def teams_config():
    try:
        value = json.loads(TEAMS_CONFIG.read_text())
        if not isinstance(value, dict) or not isinstance(value.get('token'), str) or len(value['token']) < 32:
            return {}
        if not isinstance(value.get('allowed_clients'), list) or not value['allowed_clients']:
            return {}
        return value
    except (OSError, ValueError):
        return {}

def teams_status():
    """Only a flag and server timestamps cross into the display API."""
    try:
        value = json.loads(TEAMS_STATE.read_text())
        if not isinstance(value, dict):
            value = {}
    except (OSError, ValueError):
        value = {}
    event_at = value.get('last_event_at')
    received_at = value.get('last_received_at')
    initialized = number(event_at) and event_at > 0
    return {'configured': bool(teams_config()), 'initialized': bool(initialized),
            'pending': bool(initialized and value.get('pending') is True),
            'last_event_at': event_at if initialized else None,
            'last_received_at': received_at if number(received_at) and received_at > 0 else None}

def record_teams_signal(event):
    with TEAMS_LOCK:
        previous = teams_status()
        now = time.time()
        received = previous['last_received_at']
        if event == 'received':
            received = max(now, (received or 0) + .000001)
        state = {'schema': 1, 'last_event_at': now, 'last_received_at': received, 'pending': event == 'received'}
        TEAMS_STATE.parent.mkdir(parents=True, exist_ok=True)
        temporary = TEAMS_STATE.with_suffix('.tmp')
        temporary.write_text(json.dumps(state, allow_nan=False) + '\n')
        temporary.chmod(0o600)
        os.replace(temporary, TEAMS_STATE)

def select_weather(payload, now):
    """The forecast endpoint is explicitly requested in Fahrenheit and mph."""
    current, daily = payload.get('current', {}), payload.get('daily', {})
    if payload.get('current_units', {}).get('temperature_2m') != '°F':
        raise ValueError('Unexpected temperature unit')
    required = ('time', 'temperature_2m', 'apparent_temperature', 'weather_code', 'wind_speed_10m')
    if not all(number(current.get(key)) for key in required) or not -300 <= now-current['time'] <= 3600:
        raise ValueError('Missing or old current conditions')
    def first(key):
        values = daily.get(key, [])
        return values[0] if values and number(values[0]) else None
    return {'available': True, 'checked_at': now, 'observed_at': current['time'],
            'location': 'Lakeview', 'unit': '°F', 'provider': 'Open-Meteo',
            'temperature': current['temperature_2m'], 'feels_like': current['apparent_temperature'],
            'code': current['weather_code'], 'wind_mph': current['wind_speed_10m'],
            'high': first('temperature_2m_max'), 'low': first('temperature_2m_min'),
            'rain_chance': first('precipitation_probability_max'), 'refresh_failed': False}

def fetch_weather():
    location = json.loads((FEED.parent / 'weather-location.json').read_text())
    query = urlencode({'latitude': float(location['latitude']), 'longitude': float(location['longitude']),
        'current': 'temperature_2m,apparent_temperature,weather_code,wind_speed_10m',
        'daily': 'temperature_2m_max,temperature_2m_min,precipitation_probability_max',
        'temperature_unit': 'fahrenheit', 'wind_speed_unit': 'mph', 'precipitation_unit': 'inch',
        'timeformat': 'unixtime', 'timezone': 'UTC', 'forecast_days': 2})
    request = urllib.request.Request('https://api.open-meteo.com/v1/forecast?' + query,
                                    headers={'User-Agent': 'HALHome/0.1 (personal weather display)'})
    with urllib.request.urlopen(request, timeout=12) as response:
        body = response.read(200_001)
    if len(body) > 200_000:
        raise ValueError('Weather response too large')
    return select_weather(json.loads(body), time.time())

def update_weather():
    while True:
        try:
            selected = fetch_weather()
            with LOCK:
                WEATHER.update(selected)
        except Exception:
            with LOCK:
                WEATHER['refresh_failed'] = True
        time.sleep(600)

def useful_alerts(snapshot, now):
    alerts = []
    def add(key, message, severity='warning'):
        alerts.append({'id': key, 'message': message, 'severity': severity})
    if snapshot.get('feed_stale'):
        add('feed', 'Server status is out of date')
        return alerts
    services = snapshot.get('services', [])
    if not services or any(service.get('stale') for service in services):
        add('services-stale', 'Service monitoring is out of date')
    for service in services:
        if not service.get('stale') and not service.get('online'):
            add(service['id'], service['label'] + ' is unavailable', 'critical')
    hal = snapshot.get('hal', {})
    if not hal.get('ready') and any(s.get('id') == 'hal-discord' and s.get('online') for s in services):
        add('hal-heartbeat', 'HAL is running but its heartbeat is missing')
    for disk in snapshot.get('host', {}).get('storage', []):
        if number(disk.get('used_percent')) and disk['used_percent'] >= 90:
            add('storage-' + disk['label'], disk['label'] + ' is ' + str(round(disk['used_percent'])) + '% full',
                'critical' if disk['used_percent'] >= 97 else 'warning')
    for name, limit in (('work', 600), ('codex', 900), ('weather', 1800)):
        data = snapshot.get(name, {})
        fresh = data.get('available') and not data.get('refresh_failed') and number(data.get('checked_at')) and -5 <= now-data['checked_at'] < limit
        if not fresh:
            add(name + '-stale', {'work': 'Work calendar', 'codex': 'Codex usage', 'weather': 'Local weather'}[name] + ' needs an update')
        if name == 'codex' and fresh:
            for window in data.get('windows', []):
                used, resets = window.get('used_percent'), window.get('resets_at')
                if number(used) and used >= 90 and number(resets) and resets > now:
                    minutes = window.get('window_minutes', 0)
                    label = str(round(minutes/60))+'h' if minutes < 1440 else str(round(minutes/1440))+'d'
                    add('codex-' + label, 'Codex ' + label + ' limit: ' + str(round(used)) + '% used', 'critical' if used >= 100 else 'warning')
    return alerts

def clean_text(value, limit=250):
    return ' '.join(html.unescape(re.sub(r'<[^>]*>', '', value or '')).split())[:limit]

def outage_time(value):
    if not isinstance(value,str):
        return None
    try:
        date=datetime.fromisoformat(value.replace('Z','+00:00'))
    except ValueError:
        try:
            date=parsedate_to_datetime(value)
        except (ValueError,TypeError):
            return None
    return date.timestamp() if date.tzinfo is not None else None

def select_outages(source, kind, payload, homepage, now):
    """Select active reports with attribution; never infer a global outage from a failed check."""
    items=[]
    def add(title,status,updated,link=None,severity='warning'):
        title=clean_text(title,200)
        if not title:
            raise ValueError('Missing incident title')
        candidate=link or homepage
        parts=urlsplit(candidate)
        url=candidate if parts.scheme=='https' and parts.hostname==urlsplit(homepage).hostname and not parts.username and not parts.password else homepage
        items.append({'source':source,'title':title,'status':status,'updated_at':outage_time(updated),
                      'url':url,'severity':severity,'checked_at':now})
    if kind=='microsoft':
        status=payload.get('Status')
        if status in ('Available','Operational'):
            return []
        if status not in ('Service degradation','Service interruption','Extended recovery'):
            raise ValueError('Unknown provider status')
        add(payload.get('Title'),status,payload.get('LastUpdatedTime'),severity='critical' if status=='Service interruption' else 'warning')
    elif kind=='statuspage':
        if not isinstance(payload.get('incidents'),list):
            raise ValueError('Missing incident list')
        for incident in payload['incidents'][:30]:
            if incident.get('status') in ('investigating','identified','monitoring'):
                add(incident.get('name'),incident['status'].capitalize(),incident.get('updated_at'),incident.get('shortlink'),
                    'critical' if incident.get('impact') in ('major','critical') else 'warning')
    elif kind=='rss':
        root=ET.fromstring(payload)
        if root.tag!='rss' or root.find('channel') is None:
            raise ValueError('Not a status RSS feed')
        for item in root.findall('./channel/item')[:30]:
            # Provider RSS explicitly labels each latest incident state. Resolved history is excluded.
            description=clean_text(re.sub(r'<[^>]*>',' ',item.findtext('description') or ''))
            match=re.match(r'^Status:\s*(Investigating|Identified|Monitoring|Resolved|Postmortem)\b',description)
            if not match:
                raise ValueError('Unknown status RSS state')
            if match[1] in ('Investigating','Identified','Monitoring'):
                add(item.findtext('title'),match[1],item.findtext('pubDate'),item.findtext('link'))
    else:
        raise ValueError('Unknown status format')
    return items

def fetch_outages(source):
    label,url,kind,homepage=source
    request=urllib.request.Request(url,headers={'User-Agent':'HALHome/0.1 (personal service-status display)'})
    with urllib.request.urlopen(request,timeout=10) as response:
        body=response.read(2_000_001)
    if len(body)>2_000_000:
        raise ValueError('Status response too large')
    return select_outages(label,kind,body if kind=='rss' else json.loads(body),homepage,time.time())

def refresh_outages(previous):
    current={}
    failed=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures=[(source[0],pool.submit(fetch_outages,source)) for source in OUTAGE_SOURCES]
        for label,future in futures:
            try:
                current[label]=future.result()
            except Exception:
                failed.append(label)
                current[label]=previous.get(label,[])
    now=time.time()
    # An expired or failed feed never becomes an all-clear message.
    items=[item for label,_,_,_ in OUTAGE_SOURCES for item in current[label]
           if number(item.get('checked_at')) and -5<=now-item['checked_at']<3600]
    with LOCK:
        OUTAGES.update(checked_at=now,items=items[:30],unavailable_sources=failed)
    return current

def update_outages():
    previous={}
    while True:
        previous=refresh_outages(previous)
        time.sleep(300)

def earthquake_headline(title):
    return bool(re.search(r'\b(?:earthquakes?|quakes?|aftershocks?|tsunamis?)\b', title, re.IGNORECASE))


def major_world_news(title):
    """High-impact international stories eligible for the US-focused news selection."""
    title = title.casefold()
    if re.search(r'\b(could|might|may|anniversary|years? ago|history|explained)\b', title):
        return False
    if re.search(r'\b(declares? war|ceasefire (?:deal|agreement)|nuclear (?:attack|accident)|military coup|president.{0,40}(?:assassinated|overthrown))\b', title):
        return True
    if re.search(r'\b(president|prime minister|pope)\b.{0,45}\b(dies|dead|resigns?|elected|wins?|assassinated)\b|\b(elected|wins?)\b.{0,40}\b(president|prime minister)\b', title):
        return True
    if re.search(r'\b(launch\w*.{0,20}invasion|declares?.{0,30}global.{0,20}(?:health )?emergency)\b', title):
        return True
    return bool(re.search(r'\b(?:kills?|killed|dead|deaths?)\b.{0,30}\b[1-9][0-9]{2,}\b|\b[1-9][0-9]{2,}\b.{0,30}\b(?:killed|dead|deaths?)\b', title))


def major_earthquake_news(title):
    """Only catastrophe-scale quake coverage, never a routine magnitude report."""
    title = title.casefold()
    if not earthquake_headline(title) or re.search(
            r'\b(could|might|anniversary|years? ago|history|explained|prediction|opinion)\b', title):
        return False
    return major_world_news(title) or bool(re.search(
        r'\b(catastrophic|devastating|mass casualties|widespread (?:destruction|devastation)|national emergency)\b'
        r'|\b(?:hundreds|thousands)\b.{0,35}\b(?:dead|killed|missing|displaced)\b'
        r'|\b(?:kills?|killed)\b.{0,20}\b(?:hundreds|thousands)\b', title))


def federal_veto_event(title):
    """Recognise completed actions. A proposed override is distinct from a vote result."""
    title = title.casefold()
    if 'veto' not in title or re.search(r'\b(if|unless|whether|might|could|would|may|what to know)\b', title):
        return None
    if (re.search(r'\b(?:congress|house|senate) (?:overrides|overrode|has overridden|votes to override)\b'
                  r'.{0,65}\bveto\b', title)
            and not re.search(r'\b(?:governor|state house|state senate)\b', title)):
        return 'Congressional veto override'
    if (re.search(r'(?:^(?:the )?president|\bu\.?s\.? president|\btrump|\bwhite house) '
                  r'(?:vetoes|(?:has )?vetoed|announces veto of)\b', title)
            and re.search(r'\b(?:bill|legislation|measure|resolution|act)\b', title)):
        return 'Presidential veto'
    return None


def veto_topic(title):
    """Use the bill's subject for grouping, ignoring timing and follow-up clauses."""
    subject = re.split(r'\bveto(?:es|ed)?\b', title.casefold(), maxsplit=1)[-1]
    subject = re.split(r'[.,;:]|\b(?:minutes|hours|before|after|as|despite|amid)\b', subject, maxsplit=1)[0]
    generic = {'bill', 'legislation', 'measure', 'resolution', 'the', 'new', 'act', 'more',
               'requiring', 'release', 'files', 'transparency', 'requires', 'for', 'and'}
    return tuple(word for word in re.findall(r'[a-z0-9]{3,}', subject) if word not in generic)


def news_breaking_reason(title, categories):
    """Publisher alerts or significant current events, across news categories."""
    title = title.casefold()
    tech = r'\b(cloudflare|microsoft 365|azure|aws|openai|chatgpt|discord|tailscale|cloud service|website|server)\b'
    if re.search(tech, title) and re.search(r'\b(outage|outages|disruption|down)\b', title):
        return None
    if re.search(r'\b(could|might|anniversary|years? (?:ago|after)|prediction|explained|opinion|preview)\b', title):
        return None
    if earthquake_headline(title):
        return 'Major developing world event' if major_earthquake_news(title) else None
    if re.match(r'^breaking(?:\s+news)?\s*[:\-–—!]', title) or any(
            category in ('breaking', 'breaking news', 'urgent', 'news alert') for category in categories):
        return 'Publisher breaking-news alert'
    if major_world_news(title):
        return 'Major developing world event'
    veto = federal_veto_event(title)
    if veto:
        return veto
    rules = (
        (r'\b(hurricane|typhoon|tornado|wildfire|floods?|flooding)\b', r'\b(landfall|emergency|evacuat\w*|kills?|killed|deaths?|dead)\b', 'Major natural disaster'),
        (r'\b(shooting|explosion|bombing|plane crash|train crash|bridge collapse|terror(?:ist)? attack)\b', r'\b(kills?|killed|deaths?|dead|emergency|injured)\b', 'Major public-safety incident'),
        (r'\b(supreme court|federal court|appeals court)\b', r'\b(rules?|strikes down|blocks?|overturns?|upholds?)\b', 'Major court decision'),
        (r'\b(president|congress|senate|government|governor)\b', r'\b(resigns?|impeach\w*|assassin\w*|declares? (?:an? )?emergency|shuts? down|shutdown begins|passes? .{0,25}(?:law|bill))\b', 'Major government development'),
        (r'\b(election|presidential race|senate race|governor race)\b', r'\b(wins?|elected|results? confirmed|concedes?|called for)\b', 'Election result'),
        (r'\b(federal reserve|fed|stock market|wall street|bank)\b', r'\b(cuts? .{0,20}rates?|raises? .{0,20}rates?|crash\w*|collaps\w*|emergency|fails?|failure|trading halt)\b', 'Major financial development'),
        (r'\b(cdc|fda|who|health|outbreak|pandemic|epidemic)\b', r'\b(emergency|declares?|approves?|recalls?|deadly|deaths?)\b', 'Major public-health development'),
    )
    for subject, action, reason in rules:
        if re.search(subject, title) and re.search(action, title):
            return reason
    return None


def informative_news_title(title):
    """Keep headlines that state information rather than ask the viewer to click."""
    title = unicodedata.normalize('NFKC', html.unescape(title or ''))
    return bool(title.strip()) and not re.search(
        r'[?¿‽⁇⁈⁉]|\b(?:here[’\']s what|what you need to know|everything you need to know|'
        r'click (?:here|to)|read (?:on|more) to find out)\b', title, re.IGNORECASE)


class NewsSummaryText(HTMLParser):
    """Extract publisher prose, keeping markup and embedded media out of summaries."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.hidden += 1
        if tag in ('p', 'div', 'br', 'li') and not self.hidden:
            self.parts.append(' ')

    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self.hidden = max(0, self.hidden - 1)
        if tag in ('p', 'div', 'li') and not self.hidden:
            self.parts.append(' ')

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def news_summary(item, title, limit=240):
    """Use complete publisher sentences where possible, never invent an answer."""
    for field in ('description', '{http://purl.org/rss/1.0/modules/content/}encoded'):
        parser = NewsSummaryText()
        parser.feed((item.findtext(field) or '')[:20000])
        prose = ' '.join(''.join(parser.parts).split())
        prose = re.split(r'\b(?:read (?:the full (?:article|story)|more)|click here|continue reading)\b',
                         prose, maxsplit=1, flags=re.IGNORECASE)[0].strip()
        if not prose or prose.casefold().rstrip('.…') == title.casefold().rstrip('.…'):
            continue
        sentences = re.split(r'(?<=[.!?])\s+(?=[A-Z0-9“\"\'])', prose)
        selected = []
        for sentence in sentences:
            if not informative_news_title(sentence):
                continue
            if len(' '.join(selected + [sentence])) > limit:
                if not selected:
                    selected = [sentence[:limit-1].rsplit(' ', 1)[0].rstrip(' ,;:') + '…']
                break
            selected.append(sentence)
            if len(selected) == 2:
                break
        if selected:
            return ' '.join(selected)
    return ''


def select_news(label, body, now):
    root = ET.fromstring(body)
    if root.tag != 'rss' or root.find('channel') is None:
        raise ValueError('Not a news RSS feed')
    selected = []
    for item in root.findall('./channel/item')[:100]:
        title = clean_text(item.findtext('title'), limit=5000)
        if not informative_news_title(title):
            continue
        title = title[:250]
        url = (item.findtext('link') or '').strip()
        parts = urlsplit(url)
        if parts.scheme != 'https' or not parts.hostname or parts.username or parts.password:
            url = ''
        published = outage_time(item.findtext('pubDate'))
        is_quake = earthquake_headline(title)
        if is_quake and not major_earthquake_news(title):
            continue
        if label == 'BBC World' and not (major_world_news(title) or major_earthquake_news(title)):
            continue
        categories = [clean_text(node.text).casefold() for node in item.findall('category')]
        reason = news_breaking_reason(title, categories)
        breaking_for = 43200
        breaking = bool(reason and published is not None and -300 <= now-published < breaking_for)
        identity = url.split('?', 1)[0].split('#', 1)[0] if url else label + ':' + title
        selected.append({'id': 'news:' + hashlib.sha256(identity.encode()).hexdigest(),
                         'title': title, 'summary': news_summary(item, title),
                         'source': label, 'url': url, 'published_at': published,
                         'image_url': rss_image_url(item),
                         'checked_at': now, 'breaking': breaking, 'breaking_until': published + breaking_for if breaking else None,
                         'breaking_reason': reason if breaking else None,
                         'region': 'International' if label == 'BBC World' else 'US-focused',
                         'breaking_priority': 3 if reason == 'Major developing world event' else 2})
    return [item for item in selected if item['breaking']] + [item for item in selected if not item['breaking']][:10]

def fetch_news(source):
    label, url = source
    request = urllib.request.Request(url, headers={'User-Agent': 'HALHome/0.1 (personal RSS display)'})
    with urllib.request.urlopen(request, timeout=8) as response:
        body = response.read(2_000_001)
    if len(body) > 2_000_000:
        raise ValueError('Feed exceeds maximum size')
    return select_news(label, body, time.time())

def refresh_news(previous):
    current, failed = {}, []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = [(label, pool.submit(fetch_news, (label, url))) for label, url in NEWS_FEEDS]
        for label, future in futures:
            try:
                current[label] = future.result()
            except Exception:
                failed.append(label)
                current[label] = previous.get(label, [])
    now, items, seen = time.time(), [], set()
    # Interleave topics and sources so technology cannot dominate the panel.
    candidates = []
    for index in range(max((len(source) for source in current.values()), default=0)):
        for label, _ in NEWS_FEEDS:
            if index >= len(current[label]):
                continue
            item = current[label][index]
            if not number(item.get('checked_at')) or not -5 <= now-item['checked_at'] < 3600:
                continue
            candidates.append(item)
    candidates.sort(key=lambda item: (not bool(item.get('breaking')), item['source'] in failed,
                                    item.get('region') not in ('US', 'US-focused') if item.get('breaking') else False,
                                    -item.get('breaking_priority', 2) if item.get('breaking') else 0,
                                    -(item.get('published_at') or 0) if item.get('breaking') else 0))
    quake_count = 0
    pinned_vetoes = set()
    followups = []
    for item in candidates:
        if not informative_news_title(item.get('title')):
            continue
        key = item['title'].casefold()
        identity = item.get('id', key)
        if key in seen or identity in seen:
            continue
        if earthquake_headline(item['title']):
            if not major_earthquake_news(item['title']) or quake_count >= 1:
                continue
            quake_count += 1
        seen.update((key, identity))
        # Keep the freshest report pinned and other publishers in normal rotation.
        # Copy before demoting so a failed feed can still supply its cached alert.
        if item.get('breaking') and federal_veto_event(key) == 'Presidential veto':
            topic = veto_topic(key)
            if topic in pinned_vetoes:
                followups.append(dict(item, breaking=False, breaking_reason=None, breaking_until=None))
                continue
            if topic:
                pinned_vetoes.add(topic)
        items.append(item)
    # Spread alternate coverage through the ordinary rows, after all alerts.
    first_normal = sum(bool(item.get('breaking')) for item in items)
    spacing = (len(items) - first_normal) // (len(followups) + 1)
    for index, item in enumerate(followups, 1):
        items.insert(first_normal + index * (spacing + 1) - 1, item)
    with LOCK:
        NEWS.update(checked_at=now, items=items[:200], unavailable_sources=failed)
    # Publish text promptly, then enrich the same selected stories with bounded cached thumbnails.
    enriched = add_news_images([dict(item) for item in items[:200]])
    with LOCK:
        NEWS.update(items=enriched)
    return current

def update_news():
    previous = {}
    while True:
        started = time.monotonic()
        previous = refresh_news(previous)
        time.sleep(max(1, 300-(time.monotonic()-started)))

def dashboard():
    try:
        snapshot = json.loads(FEED.read_text())
        if not isinstance(snapshot, dict):
            raise ValueError('Invalid snapshot')
    except (OSError, ValueError):
        snapshot = {'schema': 1, 'collected_at': None, 'services': [], 'reminders': {'available': False}}
    now = time.time()
    collected = snapshot.get('collected_at')
    snapshot['feed_stale'] = not isinstance(collected, (int, float)) or not -5 <= now - collected <= 60
    snapshot['served_at'] = now
    for name in ('work','codex'):
        try:
            value=json.loads((FEED.parent / (name+'.json')).read_text())
            if not isinstance(value,dict):raise ValueError('Invalid selected data')
        except (OSError,ValueError):
            value={'available':False,'checked_at':None}
        snapshot[name]=value
    with LOCK:
        snapshot['news'] = dict(NEWS)
        snapshot['weather'] = dict(WEATHER)
        snapshot['outages'] = dict(OUTAGES)
    snapshot['alerts'] = useful_alerts(snapshot, now)
    snapshot['teams'] = teams_status()
    return snapshot

def activity_update(previous):
    """Wait for a change or send a heartbeat. A stale producer never reports busy."""
    path = FEED.with_name('activity.json')
    deadline = time.monotonic() + 4
    while True:
        try:
            stat = path.stat()
            if stat.st_size > 16384 or not -2 <= time.time() - stat.st_mtime <= 6:
                return None
            raw = path.read_bytes()
            revision = hashlib.sha256(raw).hexdigest()[:24]
            if previous != revision or time.monotonic() >= deadline:
                state = json.loads(raw)
                return {'revision': revision, 'running': state['running'], 'signals': state['signals']}
        except (OSError, ValueError, TypeError, KeyError):
            return None
        time.sleep(.08)


class Handler(BaseHTTPRequestHandler):
    server_version = 'HALHome'
    sys_version = ''

    def log_message(self, format, *args):
        # Do not log request paths, authorization headers or display contents.
        pass

    def respond(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == '/healthz':
            self.respond(200, {'ok': True})
            return
        supplied = self.headers.get('Authorization', '')
        expected = 'Bearer ' + self.server.token
        if self.client_address[0] not in ALLOWED_CLIENTS or not hmac.compare_digest(supplied, expected):
            print('API access denied: client=' + self.client_address[0] +
                  ' allowed_source=' + str(self.client_address[0] in ALLOWED_CLIENTS) +
                  ' valid_token=' + str(hmac.compare_digest(supplied, expected)), flush=True)
            self.respond(403, {'error': 'Forbidden'})
            return
        if self.path == '/api/activity':
            update = activity_update(self.headers.get('X-Activity-Revision'))
            self.respond(200 if update else 503, update or {'error': 'Activity unavailable'})
            return
        if self.path != '/api/dashboard':
            self.respond(404, {'error': 'Not found'})
            return
        self.respond(200, dashboard())

    def do_POST(self):
        self.respond(405, {'error': 'Read-only service'})

class TeamsSignalHandler(Handler):
    """Port 8770 accepts fixed received/clear events, never message contents."""
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def do_GET(self):
        config = teams_config()
        if self.client_address[0] not in config.get('allowed_clients', []):
            self.respond(403, {'error': 'Forbidden'})
            return
        nonce = config.get('setup_nonce', '')
        expires = config.get('setup_expires_at')
        if (not nonce or not number(expires) or time.time() >= expires
                or not hmac.compare_digest(self.path.encode(), ('/setup/' + nonce).encode())):
            self.respond(404, {'error': 'Not found'})
            return
        # No JavaScript, request echoes, third-party assets or credential logging.
        endpoint = html.escape(str(config.get('receiver_url', '')), quote=True)
        token = html.escape(config['token'], quote=True)
        body = ('''<!doctype html><html lang="en"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>HAL Teams setup</title><style>body{font:18px/1.6 system-ui;background:#101e2e;color:#f0f5fa;padding:24px;max-width:650px;margin:auto}input{box-sizing:border-box;width:100%;font:16px monospace;padding:12px;background:#1c3045;color:white;border:1px solid #6d879e;border-radius:8px}h1{font-size:28px}small{color:#bdcbd9}</style>
<h1>Teams → HAL</h1><p>This shortcut sends a fixed signal only. Do not pass Shortcut Input or notification text.</p>
<p>1. Add <b>Get Contents of URL</b> in Shortcuts. Use this URL:</p><input aria-label="Receiver URL" readonly value="''' + endpoint + '''">
<p>2. Set Method to <b>POST</b>. Add a header named <b>Authorization</b> with this value:</p><input aria-label="Authorization header" readonly value="Bearer ''' + token + '''">
<p>3. Set Request Body to <b>JSON</b>. Add one Text field: <b>event</b> = <b>received</b>.</p>
<p>4. Add a <b>Notification</b> automation for <b>Microsoft Teams</b>. Enable automatic running, including while locked if offered. Run once manually and allow the connection.</p>
<p>The TV badge appears within about 15 seconds while Home is open. Dismiss it on the TV after checking Teams.</p>
<p>Optional: create a second shortcut with <b>event</b> = <b>clear</b> and an App automation when Teams opens. This clears the signal; it does not verify all messages were read.</p>
<small>This private setup page expires automatically. Keep Tailscale connected. Only notifications delivered to this iPhone generate signals.</small></html>''').encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        config = teams_config()
        if not config or self.client_address[0] not in config.get('allowed_clients', []):
            self.respond(403, {'error': 'Forbidden'})
            return
        # Scheme is case-insensitive; surrounding whitespace is common when pasting on iPhone.
        supplied = self.headers.get('Authorization', '').strip()
        parts = supplied.split(None, 1)
        if not supplied:
            self.respond(403, {'error': 'Authorization header missing',
                               'hint': 'Add the Authorization header from the private setup page.'})
            return
        if len(parts) != 2 or parts[0].lower() != 'bearer':
            self.respond(403, {'error': 'Authorization header format incorrect',
                               'hint': 'Copy the entire value, including Bearer and the space before the key.'})
            return
        if not hmac.compare_digest(parts[1].strip().encode(), config['token'].encode()):
            self.respond(403, {'error': 'Receiver key does not match',
                               'hint': 'Select All and copy the full Authorization value from the private setup page.'})
            return
        if self.path != '/teams':
            self.respond(404, {'error': 'Not found'})
            return
        if self.headers.get('Transfer-Encoding') or self.headers.get_content_type() != 'application/json':
            self.respond(400, {'error': 'A fixed JSON event is required'})
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            length = 0
        if not 1 <= length <= 128:
            self.respond(413, {'error': 'Event size must be 1 to 128 bytes'})
            return
        try:
            event = json.loads(self.rfile.read(length))
            if (not isinstance(event, dict) or set(event) != {'event'}
                    or event['event'] not in ('received', 'clear')):
                raise ValueError('Invalid event')
        except (ValueError, UnicodeError):
            self.respond(400, {'error': 'Only received or clear events are accepted'})
            return
        try:
            record_teams_signal(event['event'])
        except OSError:
            self.respond(503, {'error': 'Signal storage unavailable'})
            return
        self.respond(200, {'ok': True})

if __name__ == '__main__':
    token = TOKEN_PATH.read_text().strip()
    if len(token) < 32:
        raise SystemExit('A dashboard token of at least 32 characters is required')
    server = ThreadingHTTPServer((os.getenv('LISTEN_ADDRESS', '127.0.0.1'), 8768), Handler)
    server.token = token
    if teams_config():
        receiver = ThreadingHTTPServer((os.getenv('LISTEN_ADDRESS', '127.0.0.1'), 8770), TeamsSignalHandler)
        threading.Thread(target=receiver.serve_forever, daemon=True).start()
        print('Private Teams signal receiver listening on port 8770', flush=True)
    threading.Thread(target=update_news, daemon=True).start()
    threading.Thread(target=update_weather, daemon=True).start()
    threading.Thread(target=update_outages, daemon=True).start()
    print('TV Live Dashboard read-only API listening on port 8768', flush=True)
    server.serve_forever()
