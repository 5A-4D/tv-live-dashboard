"""Recognise explicit knowledge operations without executing or opening anything."""
import os
from pathlib import Path
import re
import shlex

HOME = Path.home()
PROJECTS = HOME / 'Projects'
VAULT = HOME / 'Documents/Server Infrastructure'
WIKI_CHECK = PROJECTS / 'infrastructure/wiki_check.py'
MEMORIES = HOME / '.codex/memories'
DATABASES = {HOME / '.codex/memories_1.sqlite', PROJECTS / 'hal-discord-bot/data/hal.sqlite3',
             Path('/opt/hal/data/hal.sqlite3')}
FILE_TOOLS = frozenset('cat head tail less more wc ls stat find fd rg grep git-grep sed awk '
                       'bat cut sort diff cp mv rm touch tee mkdir vim nvim nano sqlite3'.split())


def local_path(value, cwd):
    if not isinstance(value, str) or not value or '\0' in value:
        return None
    for alias in ('~', '$HOME', '${HOME}'):
        if value.startswith(alias + '/'):
            value = str(HOME) + value[len(alias):]
            break
    return Path(os.path.normpath(cwd / value))


def path_label(value, cwd=PROJECTS):
    path = local_path(value, cwd)
    if path is None:
        return None
    if path.is_relative_to(VAULT):
        return 'Obsidian'
    if path.is_relative_to(MEMORIES) or path in DATABASES:
        return 'Memory'
    return None


def tool_label(name):
    if not isinstance(name, str):
        return None
    for service, label in [('obsidian', 'Obsidian'), ('memory', 'Memory')]:
        if name.startswith(('mcp__' + service + '__', service + '.')):
            return label
    if name in {'memory_search', 'memory_get', 'memory_store', 'memory_read', 'memory_write'}:
        return 'Memory'
    return None


def patch_labels(text, cwd):
    if isinstance(text, str):
        for match in re.finditer(r'^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)$',
                                 text[:262144], re.M):
            if label := path_label(match[1], cwd):
                yield label


def operands(name, args):
    # Patterns, sed expressions and SQL strings are not filenames.
    if name == 'sqlite3':
        return [arg for arg in args if not arg.startswith('-')][:1]
    pattern = name in {'rg', 'grep', 'sed', 'awk', 'fd', 'git-grep'}
    skip = False
    files = []
    for arg in args:
        if skip:
            skip = False
        elif arg in ('-e', '--regexp', '--expression', '-f', '--file'):
            pattern, skip = False, True
        elif arg == '--files':
            pattern = False
        elif arg in ('-g', '--glob', '-n', '-C', '-A', '-B', '--type', '--max-count',
                     '-name', '-iname', '-path', '-maxdepth', '-mindepth'):
            skip = arg != '-n' or name in ('head', 'tail')
        elif arg.startswith('-'):
            continue
        elif pattern:
            pattern = False
        else:
            files.append(arg)
    return files


def shell_labels(command, cwd=PROJECTS):
    """Parse a bounded shell subset. Unknown expressions stay unclassified."""
    if isinstance(command, list) and all(isinstance(word, str) for word in command):
        command = shlex.join(command)
    if not isinstance(command, str):
        return
    command = command[:8192]
    try:
        outer = shlex.split(command)
        if len(outer) >= 3 and Path(outer[0]).name in ('bash', 'sh', 'zsh') and outer[1] in ('-lc','-c'):
            command = outer[2]
        # A here-document can contain arbitrary examples or quoted notes.
        here = re.search(r"<<\s*['\"]?(\w+)['\"]?\s*\n", command)
        source = None
        if here:
            source = command[here.end():].split('\n' + here[1], 1)[0]
            command = command[:here.start()]
        elif '<<' in command:
            command = command.split('<<', 1)[0]
        lexer = shlex.shlex(command, posix=True, punctuation_chars=';&|<>\n')
        lexer.whitespace = ' \t\r'
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return
    variables = {}
    args = []
    for token in tokens + [';']:
        if not re.fullmatch(r'[;&|\n]+', token):
            ref = re.fullmatch(r'\$(?:\{(\w+)\}|(\w+))(/.*)?', token)
            if ref and (key := ref[1] or ref[2]) in variables:
                token = variables[key] + (ref[3] or '')
            args.append(token)
            continue
        if not args:
            continue
        words, args = args, []
        if len(words) == 1 and re.match(r'^[A-Za-z_]\w*=', words[0]):
            key, value = words[0].split('=', 1)
            variables[key] = value
            continue
        name = Path(words[0]).name
        if name == 'cd' and len(words) == 2:
            cwd = local_path(words[1], cwd) or cwd
            continue
        if name == 'obsidian':
            yield 'Obsidian'
        executable = words[1] if name in ('python', 'python3') and len(words) > 1 else words[0]
        if name in ('python', 'python3'):
            if len(words) >= 3 and words[1] == '-c':
                yield from python_labels(words[2], cwd)
            elif source is not None and words[1:] in ([], ['-']):
                yield from python_labels(source, cwd)
        if local_path(executable, cwd) == WIKI_CHECK:
            yield 'Obsidian'
        for i, word in enumerate(words[:-1]):
            if word in {'>', '>>', '<'} and (label := path_label(words[i+1], cwd)):
                yield label
        if name not in FILE_TOOLS:
            continue
        files = operands(name, words[1:])
        if not files and name in ('ls', 'find', 'rg', 'fd'):
            files = ['.']
        for value in files:
            if label := path_label(value, cwd):
                yield label


def python_labels(source, cwd):
    """Recognise literal file I/O in short Python helpers. Never evaluate code."""
    import ast
    try:
        tree = ast.parse(source)
    except (ValueError, SyntaxError, RecursionError):
        return
    paths = {}

    def literal(expr):
        if isinstance(expr, ast.Name):
            return paths.get(expr.id)
        if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
            return expr.value
        if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name) and expr.func.id == 'Path' and expr.args:
            return literal(expr.args[0])
        if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Div):
            left, right = literal(expr.left), literal(expr.right)
            if left and right:
                return os.path.join(left, right)
        return None

    for stmt in tree.body:
        if not isinstance(stmt, (ast.Assign, ast.Expr, ast.With)):
            continue
        if isinstance(stmt, ast.Assign) and isinstance(stmt.targets[0], ast.Name):
            paths[stmt.targets[0].id] = literal(stmt.value)
        for node in ast.walk(stmt):
            if not isinstance(node, ast.Call):
                continue
            value = None
            if isinstance(node.func, ast.Name) and node.func.id == 'open' and node.args:
                value = literal(node.args[0])
            if isinstance(node.func, ast.Attribute):
                if node.func.attr in ('read_text','write_text','read_bytes','write_bytes','open','glob','rglob','iterdir'):
                    value = literal(node.func.value)
                elif node.func.attr == 'connect' and node.args:
                    value = literal(node.args[0])
            if label := path_label(value, cwd):
                yield label
