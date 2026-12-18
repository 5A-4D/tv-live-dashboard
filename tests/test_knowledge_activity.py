from datetime import datetime, timezone
import json
from pathlib import Path
import shlex
import tempfile
import unittest

from scripts import display_activity as display, knowledge_activity as knowledge
from scripts.collect_feed import timestamp


class KnowledgeTests(unittest.TestCase):
    def test_vault_commands_and_quoted_wrappers(self):
        vault = str(knowledge.VAULT)
        for cmd in [
            'obsidian read file=Home', f'cat "{vault}/Home.md"',
            f'cd "{vault}" && head -n 5 "Services/TV Live Dashboard.md"',
            f'v="{vault}"; rg -n "search phrase" "$v/Home.md"',
            f'rg --files "{vault}"', 'sed -i s/old/new/ ~/Documents/Server\\ Infrastructure/Home.md',
            'python3 ~/Projects/infrastructure/wiki_check.py Home.md',
            'cd infrastructure; python3 wiki_check.py Home.md',
            'echo text > "$HOME/Documents/Server Infrastructure/Home.md"',
            f'ls "{vault}"', f'cat "{vault}/Home.md" | head',
        ]:
            with self.subTest(cmd=cmd):
                self.assertEqual(display.command_category(shlex.join(['/bin/bash','-lc',cmd])), 'Obsidian')

    def test_no_prose_patterns_or_sibling_folders(self):
        vault = str(knowledge.VAULT)
        for cmd in [f'echo "{vault}/note.md"', f'rg "{vault}" README.md',
                    f'cat "{vault} backup/Home.md"', f'cat "{vault}/../private.md"',
                    'echo obsidian', 'cat README.md', 'cat memory.py',
                    'python3 other/wiki_check.py', 'cat /tmp/MEMORY.md',
                    'cat <<EOF\ncat "' + vault + '/Home.md"\nEOF',
                    'rg "obsidian" scripts', 'sqlite3 /tmp/demo "select 1"',
                    'cat "unterminated']:
            with self.subTest(cmd=cmd):
                self.assertEqual(display.command_category(cmd), 'Development')

    def test_hal_and_saved_memory_minimal_output(self):
        def at(t):
            return datetime.fromtimestamp(t,timezone.utc).isoformat()
        for summary, detail, label in [
            ('Memory recalled', None, 'Memory'), ('Memory saved', None, 'Memory'),
            ('Memory file change', None, 'Memory'), ('Vault file change', None, 'Obsidian'),
            ('Calling tool', 'mcp__memory__read_graph', 'Memory'),
            ('Calling tool', 'mcp__obsidian__search', 'Obsidian'),
            ('Running shell command', 'cat ~/.codex/memories/MEMORY.md', 'Memory'),
            ('Running shell command', 'sqlite3 -readonly /opt/hal/data/hal.sqlite3 "select 1"', 'Memory'),
            ('Running shell command', f'cat "{knowledge.VAULT}/private.md"', 'Obsidian')]:
            with self.subTest(summary=summary,detail=detail):
                progress = {'last_completed': {'started_at':at(95), 'events':[
                    {'at':at(99), 'summary':summary, 'detail':detail}]}}
                self.assertEqual(display.signals(progress,None,100,True,90,timestamp,lambda *_: []),
                    [dict(agent='HAL',device='Server',tool=label,at=99)])

    def test_codex_commands_patches_and_tools(self):
        vault = str(knowledge.VAULT)
        events = [
            ('turn_context', {'cwd': vault}),
            ('response_item', {'type':'function_call','name':'exec_command',
                               'arguments':json.dumps({'cmd':'cat Home.md'})}),
            ('response_item', {'type':'custom_tool_call', 'name':'apply_patch',
                'input':'*** Begin Patch\n*** Update File: Home.md\n+private\n*** End Patch'}),
            ('response_item', {'type':'function_call','name':'mcp__memory__search_nodes'}),
            ('event_msg', {'type':'item_completed','item':{'type':'CommandExecution',
                'command':['/bin/bash','-lc','cat ~/.codex/memories/MEMORY.md'],
                'aggregated_output':'private'}}),
            ('event_msg', {'type':'item_completed','item':{'type':'CommandExecution',
                'command':['bash','-lc','head Home.md'],'cwd':vault}}),
            ('event_msg', {'type':'patch_apply_end','changes':{vault+'/private.md':{}}}),
            ('event_msg', {'type':'item_completed','item':{'type':'AgentMessage',
                'content':vault}}),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            log=Path(tmp)/'test.jsonl'
            log.write_text(''.join(json.dumps(dict(type=t,payload=p,timestamp=i))+'\n'
                                   for i,(t,p) in enumerate(events)))
            self.assertEqual(list(display.codex_records(log)), list(enumerate(
                ['Obsidian','Obsidian','Memory','Memory','Obsidian','Obsidian'],1)))

    def test_short_scripts_detect_io_only(self):
        vault = str(knowledge.VAULT)
        for code, expected in [
            (f'p=Path("{vault}") / "Home.md"\np.write_text("updated")', 'Obsidian'),
            (f'print("{vault}")', 'Development'),
            (f'print(Path("{vault}/Home.md").read_text())', 'Obsidian'),
            ('print(open("/tmp/memories.md").read())', 'Development'),
        ]:
            command = "python3 - <<'PY'\n" + code + "\nPY"
            self.assertEqual(display.command_category(command), expected)

    def test_clipped_hal_command_uses_matching_completion_only(self):
        now = 1797350400
        def at(t):
            return datetime.fromtimestamp(now-t,timezone.utc).isoformat()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder=root/'2026/12/15'
            folder.mkdir(parents=True)
            log=folder/'rollout-date-sample.jsonl'
            def command(cmd, age):
                return json.dumps({'type':'event_msg', 'timestamp':at(age), 'payload':{
                    'type':'item_completed','item':{'type':'CommandExecution','cwd':str(knowledge.VAULT),
                    'command':['bash','-lc',cmd]}}})+'\n'
            log.write_text(command('cat ~/.codex/memories/private.md',10)+command('cat Home.md',2))
            import os
            os.utime(log,(now,now))
            progress={'active':[{'session_id':'sample','started_at':at(5),'events':[
                {'at':at(3),'summary':'Running shell command','detail':'bash -lc "head ...'}]}]}
            events=display.signals(progress,root,now,True,now-60,timestamp)
            self.assertEqual([(e['agent'],e['tool']) for e in events],
                             [('HAL','Development'),('HAL','Obsidian')])
            self.assertFalse(display.signals(progress,root,now,False,now-60,timestamp))
