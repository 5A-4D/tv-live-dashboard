"""Local dashboard telemetry. Emit only measurements and fixed activity labels."""
import json
from pathlib import Path
import shlex
import time
from functools import lru_cache

if __package__:
    from . import knowledge_activity as knowledge
else:
    import knowledge_activity as knowledge

HAL_EVENTS = {
    'Memory recalled': 'Memory', 'Memory saved': 'Memory', 'Memory file change': 'Memory',
    'Vault file change': 'Obsidian',
    'Discord request accepted': 'Discord', 'Codex turn started': 'Intelligence',
    'Running shell command': 'Development', 'Starting file change': 'Development',
    'Calling tool': 'Tools', 'Searching the web': 'Web', 'Response drafted': 'Intelligence',
}
CALLS = {'image_generation_call': 'Creative', 'web_search_call': 'Web'}
TOOLS = {'web_search': 'Web', 'apply_patch': 'Development', 'image_gen': 'Creative',
         'exec_command': 'Development', 'shell_command': 'Development', 'shell': 'Development',
         'write_stdin': 'Development'}


def command_category(command, cwd=knowledge.PROJECTS):
    return command_labels(command, cwd)[0]


def command_labels(command, cwd=knowledge.PROJECTS):
    labels = tuple(dict.fromkeys(knowledge.shell_labels(command, cwd)))
    return labels or (_executable_category(command),)


def _executable_category(command):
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


def codex_records(path, *, completed_only=False):
    try:
        with path.open('rb') as stream:
            offset = max(0, stream.seek(0, 2) - 262144)
            stream.seek(offset)
            lines = stream.read(262144).splitlines()
    except OSError:
        return
    cwd = knowledge.PROJECTS
    for line in lines[bool(offset):]:
        if not any(k in line for k in (b'_call"', b'task_started"', b'task_complete"',
                                       b'turn_aborted"', b'task_aborted"', b'"turn_context"',
                                       b'"item_completed"', b'"patch_apply_end"')):
            continue
        try:
            entry = json.loads(line)
            payload = entry['payload']
            if completed_only and (entry['type'] != 'event_msg' or payload.get('type') != 'item_completed'):
                continue
            if entry['type'] == 'turn_context':
                cwd = knowledge.local_path(payload.get('cwd'), knowledge.PROJECTS) or knowledge.PROJECTS
                continue
            for label in dict.fromkeys(record_labels(entry['type'], payload, cwd)):
                yield entry['timestamp'], label
        except (ValueError, TypeError, KeyError, RecursionError, AttributeError):
            continue


def record_labels(entry_type, payload, cwd):
    kind = payload['type']
    if entry_type == 'event_msg':
        if kind in ('task_started', 'task_complete', 'turn_aborted', 'task_aborted'):
            yield 'start' if kind == 'task_started' else 'stop'
        # Newer clients wrap commands in an exec tool. Use the structured
        # completed item, never JavaScript source, stdout or message text.
        if kind == 'item_completed':
            item = payload.get('item', {})
            base = knowledge.local_path(item.get('cwd'), cwd) or cwd
            if item.get('type') == 'Extension' and item.get('kind') == 'web.search':
                yield 'Web'
            elif item.get('type') == 'CommandExecution':
                yield from knowledge.shell_labels(item.get('command'), base)
            elif item.get('type') in ('Patch', 'FileChange'):
                yield from changed_files(item.get('changes'), base)
            elif item.get('type') == 'McpToolCall':
                if label := knowledge.tool_label(item.get('tool')):
                    yield label
        elif kind == 'patch_apply_end':
            yield from changed_files(payload.get('changes'), cwd)
    elif entry_type == 'response_item':
        if kind in ('function_call', 'custom_tool_call'):
            name = payload['name']
            if name in ('shell_command', 'exec_command'):
                args = json.loads(payload.get('arguments', '{}'))
                base = knowledge.local_path(args.get('workdir') or args.get('cwd'), cwd) or cwd
                yield from command_labels(args.get('cmd', args.get('command')), base)
            elif name == 'apply_patch':
                text = payload.get('input') or payload.get('arguments')
                if isinstance(text, str) and text.lstrip().startswith('{'):
                    text = json.loads(text).get('patch')
                yield from tuple(knowledge.patch_labels(text, cwd)) or ('Development',)
            else:
                yield knowledge.tool_label(name) or TOOLS.get(name, 'Tools')
        elif kind in CALLS:
            yield CALLS[kind]


def changed_files(changes, cwd):
    if isinstance(changes, (list, dict)):
        for change in changes:
            path = change.get('path') if isinstance(change, dict) else change
            if label := knowledge.path_label(path, cwd):
                yield label


@lru_cache(maxsize=8)
def completed_labels(path, modified_ns):
    # Cache only fixed categories and timestamps, keyed by rollout version.
    return tuple((at, label) for at, label in codex_records(path, completed_only=True)
                 if label in ('Obsidian', 'Memory', 'Web') and isinstance(at, str))


@lru_cache(maxsize=8)
def session_file(root, session):
    for path in root.glob('????/??/??/rollout-*.jsonl'):
        if path.stem.endswith('-' + session):
            return path
    # A new session may appear after the first poll. Don't cache misses.
    raise FileNotFoundError


def hal_completions(root, request, intervals, now, timestamp):
    # HAL sessions are excluded from standalone Codex signals. Recover web
    # extensions for this turn and knowledge labels for clipped commands only.
    session = request.get('session_id')
    start = timestamp(request.get('started_at'))
    end = timestamp(request.get('completed_at')) or now
    if not isinstance(session, str) or not session or start is None or end < now - 40:
        return
    try:
        path = session_file(root, session)
        stamp = path.stat().st_mtime_ns
    except OSError:
        return
    if -5 <= now - stamp / 1e9 <= 40:
        for at, label in completed_labels(path, stamp):
            moment = timestamp(at)
            if moment is None or not start <= moment <= end:
                continue
            if label == 'Web' or any(a <= moment < b for a, b in intervals):
                yield at, label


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
        clipped = []
        for event in events:
            if not isinstance(event, dict):
                continue
            summary = event.get('summary')
            label = HAL_EVENTS.get(summary) if isinstance(summary, str) else None
            if summary == 'Running shell command':
                detail = event.get('detail')
                at = timestamp(event.get('at'))
                if at is None or not 0 <= now - at <= 40:
                    continue
                if clipped:
                    clipped[-1][1] = min(clipped[-1][1], at)
                if isinstance(detail, str) and detail.endswith('...'):
                    clipped.append([at, now + 1])
                for category in command_labels(detail):
                    record('HAL', event.get('at'), category)
                continue
            if summary == 'Calling tool':
                label = knowledge.tool_label(event.get('detail')) or label
            if label:
                record('HAL', event.get('at'), label)
        for at, label in hal_completions(sessions, request, clipped, now, timestamp):
            record('HAL', at, label)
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
