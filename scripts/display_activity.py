"""Local dashboard telemetry. Emit only measurements and fixed activity labels."""
import json
from pathlib import Path
import shlex
import time

HAL_EVENTS = {
    'Discord request accepted': 'Discord', 'Codex turn started': 'Intelligence',
    'Running shell command': 'Development', 'Starting file change': 'Development',
    'Calling tool': 'Tools', 'Searching the web': 'Web', 'Response drafted': 'Intelligence',
}
CALLS = {'image_generation_call': 'Creative', 'web_search_call': 'Web'}
TOOLS = {'web_search': 'Web', 'apply_patch': 'Development', 'image_gen': 'Creative',
         'exec_command': 'Development', 'shell_command': 'Development', 'shell': 'Development',
         'write_stdin': 'Development'}


def command_category(command):
    """Recognise the leading executable only. Do not infer actions from prose."""
    if not isinstance(command, str):
        return 'Development'
    try:
        args = shlex.split(command[:4096])
        if len(args) >= 3 and Path(args[0]).name in ('bash', 'sh', 'zsh') and args[1] in ('-lc', '-c'):
            args = shlex.split(args[2])
    except ValueError:
        return 'Development'
    if not args:
        return 'Development'
    name = Path(args[0]).name
    if (name in ('pytest', 'jest', 'vitest') or args[1:3] in
            (['-m', 'unittest'], ['-m', 'pytest']) or args[:2] == ['npm', 'test']):
        return 'Tests'
    return {'docker': 'Infrastructure', 'systemctl': 'Infrastructure', 'adb': 'Infrastructure',
            'tailscale': 'Networking', 'ping': 'Networking', 'ip': 'Networking',
            'curl': 'Web', 'wget': 'Web', 'obsidian': 'Obsidian', 'ffmpeg': 'Media',
            'journalctl': 'Monitoring', 'nvidia-smi': 'Monitoring'}.get(name, 'Development')


def codex_events(root, now, excluded):
    # Only inspect recently modified local sessions, ignoring HAL's own turns.
    recent = []
    for path in root.glob('????/??/??/rollout-*.jsonl'):
        try:
            modified = path.stat().st_mtime
            if now - 40 <= modified <= now + 5 and not any(path.stem.endswith(s) for s in excluded):
                recent.append((modified, path))
        except OSError:
            continue
    for _, path in sorted(recent, reverse=True)[:4]:
        for at, label in codex_records(path):
            if label != 'stop':
                yield at, 'Intelligence' if label == 'start' else label


def codex_records(path):
    try:
        with path.open('rb') as stream:
            offset = max(0, stream.seek(0, 2) - 262144)
            stream.seek(offset)
            lines = stream.read(262144).splitlines()
    except OSError:
        return
    for line in lines[bool(offset):]:
        if not any(k in line for k in (b'_call"', b'task_started"', b'task_complete"', b'turn_aborted"', b'task_aborted"')):
            continue
        try:
            entry = json.loads(line)
            payload = entry['payload']
            kind = payload['type']
            if entry['type'] == 'event_msg' and kind in ('task_started', 'task_complete', 'turn_aborted', 'task_aborted'):
                label = 'start' if kind == 'task_started' else 'stop'
            elif entry['type'] != 'response_item':
                continue
            elif kind in ('function_call', 'custom_tool_call'):
                name = payload['name']
                label = TOOLS.get(name, 'Tools')
                if name in ('shell_command', 'exec_command'):
                    args = json.loads(payload.get('arguments', '{}'))
                    if isinstance(args, dict):
                        label = command_category(args.get('cmd', args.get('command')))
            else:
                label = CALLS.get(kind)
            if label:
                yield entry['timestamp'], label
        except (ValueError, TypeError, KeyError, RecursionError):
            continue


def signals(progress, sessions, now, ready, started, timestamp, codex_source=codex_events):
    latest = {}

    def record(agent, at, label):
        moment = timestamp(at)
        if moment is not None and 0 <= now - moment <= 40:
            key = (agent, label)
            latest[key] = max(moment, latest.get(key, 0))

    active = progress.get('active')
    requests = list(active) if isinstance(active, list) else []
    requests.append(progress.get('last_completed'))
    excluded = set()
    for request in requests:
        if not isinstance(request, dict):
            continue
        session = request.get('session_id')
        if isinstance(session, str) and session:
            excluded.add(session)
        events = request.get('events')
        if not ready or not isinstance(events, list) or (started and (timestamp(request.get('started_at')) or 0) < started):
            continue
        for event in events:
            if not isinstance(event, dict):
                continue
            summary = event.get('summary')
            label = HAL_EVENTS.get(summary) if isinstance(summary, str) else None
            if summary == 'Running shell command':
                label = command_category(event.get('detail'))
            if label:
                record('HAL', event.get('at'), label)
    for at, label in codex_source(sessions, now, excluded):
        record('Codex', at, label)
    return [{'agent': agent, 'device': 'Server', 'tool': label, 'at': at}
            for (agent, label), at in sorted(latest.items(), key=lambda item: item[1])]


def counters(proc):
    cpu = list(map(int, (proc / 'stat').read_text().splitlines()[0].split()[1:9]))
    routes = {row.split()[0] for row in (proc / 'net/route').read_text().splitlines()
              if len(row.split()) > 1 and row.split()[1] == '00000000'}
    links = {}
    for line in (proc / 'net/dev').read_text().splitlines():
        name, _, data = line.partition(':')
        if name.strip() in routes:
            fields = data.split()
            links[name.strip()] = (int(fields[0]), int(fields[8]))
    return time.monotonic(), sum(cpu), cpu[3] + cpu[4], links


def measurements(proc=Path('/proc')):
    result = {}
    try:
        mem = {row.split(':')[0]: int(row.split()[1]) for row in (proc / 'meminfo').read_text().splitlines()
               if row.startswith(('MemTotal:', 'MemAvailable:'))}
        result.update(ram_total_gib=round(mem['MemTotal'] / 2**20, 2),
                      ram_used_gib=round((mem['MemTotal'] - mem['MemAvailable']) / 2**20, 2))
    except (OSError, ValueError, IndexError, KeyError):
        pass
    try:
        before, total, idle, links = counters(proc)
        time.sleep(.4)
        after, end, rest, current = counters(proc)
        if 0 <= rest - idle <= end - total and end > total:
            result['cpu_percent'] = round(100 * (1 - (rest - idle) / (end - total)), 1)
        if links and links.keys() == current.keys() and after > before:
            for i, key in enumerate(('down_mbps', 'up_mbps')):
                deltas = [current[name][i] - links[name][i] for name in links]
                if min(deltas) >= 0:
                    result[key] = round(sum(deltas) * 8e-6 / (after - before), 2)
    except (OSError, ValueError, IndexError):
        pass
    return result
