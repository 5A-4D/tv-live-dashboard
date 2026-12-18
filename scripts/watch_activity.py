#!/usr/bin/env python3
"""Fast foreground activity for TV Live Dashboard. Never publish session text or identifiers."""
import json
from pathlib import Path
import time

if __package__:
    from . import collect_feed as feed, display_activity as display
else:
    import collect_feed as feed
    import display_activity as display


class Turns:
    """Keep an observed turn open across silent periods and bounded log tails."""
    def __init__(self):
        self.files = {}
        self.active = set()

    def events(self, root, now, excluded):
        recent = []
        for path in root.glob('????/??/??/rollout-*.jsonl'):
            try:
                stamp = path.stat().st_mtime_ns
            except OSError:
                continue
            # Expire orphaned sessions after an hour without any writes.
            if not -5 <= now - stamp/1e9 < 3600 or any(path.stem.endswith(s) for s in excluded):
                continue
            recent.append((stamp, path))
        keep = {path for _, path in recent}
        self.active.intersection_update(keep)
        for path in self.files.keys() - keep:
            del self.files[path]
        for stamp, path in sorted(recent, reverse=True):
            if path not in self.files or self.files[path][0] != stamp:
                records = []
                for at, label in display.codex_records(path):
                    moment = feed.timestamp(at)
                    if moment is None or moment > now + 5:
                        continue
                    if label == 'stop':
                        self.active.discard(path)
                        continue
                    if label == 'start':
                        self.active.add(path)
                        label = 'Intelligence'
                    if moment >= now - 40:
                        records.append((at, label))
                self.files[path] = (stamp, records)
            if stamp/1e9 >= now - 40:
                yield from self.files[path][1]


def glasses_activity(value, now):
    """Consume fixed OpenClaw telemetry; never inspect its transcripts."""
    updated, at = value.get('updated'), value.get('at')
    if (not isinstance(updated, (int, float)) or not 0 <= now-updated <= 6
            or not isinstance(at, (int, float)) or not 0 < at <= now):
        return False, []
    signals = ([{'agent': 'Codex', 'device': 'Server', 'tool': 'MemoMind', 'at': at}]
               if now-at <= 40 else [])
    return value.get('running') is True, signals


def status(turns, now, sessions):
    progress = feed.read_json(feed.BOT_DATA / 'live-progress.json')
    beat = feed.read_json(feed.BOT_DATA / 'hal-heartbeat.json')
    age = feed.age(beat.get('timestamp'), now)
    ready = beat.get('ready') is True and age is not None and -2 <= age <= 45
    report = feed.read_json(feed.BOT_DATA / 'container-status.json')
    started = next((feed.timestamp(c.get('started_at')) for c in report.get('containers', [])
                    if isinstance(c, dict) and c.get('name') == 'hal-discord'), None)
    running = []
    active = progress.get('active')
    if ready and isinstance(active, list):
        for request in active:
            start = feed.timestamp(request.get('started_at')) if isinstance(request, dict) else None
            if start and (started or 0) <= start <= now + 2:
                running.append('HAL')
                break
    events = display.signals(progress, sessions, now, ready, started, feed.timestamp, turns.events)
    glasses_running, glasses_signals = glasses_activity(feed.read_json(
        Path.home()/'.local/state/glasses-bridge/activity.json'), now)
    events.extend(glasses_signals)
    if glasses_running or turns.active:
        running.append('Codex')
    return {'running': running, 'signals': events}


def main():
    destination = feed.ROOT / 'state/feed/activity.json'
    temp = destination.with_suffix('.tmp')
    turns = Turns()
    previous = None
    touched = 0
    while True:
        current = status(turns, time.time(), Path.home()/'.codex/sessions')
        if previous != current or not destination.exists():
            temp.write_text(json.dumps(current, allow_nan=False))
            temp.chmod(0o600)
            temp.replace(destination)
            previous = current
            touched = time.monotonic()
        elif time.monotonic() - touched >= 2:
            destination.touch()
            touched = time.monotonic()
        time.sleep(.20)


if __name__ == '__main__':
    main()
