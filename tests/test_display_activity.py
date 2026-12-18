from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import display_activity as display
from scripts.collect_feed import timestamp


class ActivityTests(unittest.TestCase):
    def test_web_extensions_keep_their_agent_and_only_publish_the_category(self):
        now = 1797350400
        def at(age):
            return datetime.fromtimestamp(now-age, timezone.utc).isoformat()
        def event(age, kind='web.search', item_type='Extension'):
            return json.dumps({'type':'event_msg', 'timestamp':at(age), 'payload':{
                'type':'item_completed', 'item':{'type':item_type, 'kind':kind,
                'query':'private', 'results':['private']}}}) + '\n'
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            directory = root/'2026/12/15'
            directory.mkdir(parents=True)
            for session, records in [
                    ('standalone', event(4)+event(1,'other')+event(0,item_type='AgentMessage')),
                    ('discord', event(12)+event(3)+event(1))]:
                path = directory/f'rollout-date-{session}.jsonl'
                path.write_text(records)
                os.utime(path, (now, now))
            request = {'session_id':'discord', 'started_at':at(6), 'completed_at':at(2), 'events':[]}
            def signals():
                return display.signals({'last_completed':request}, root, now, True, now-60, timestamp)
            codex = dict(agent='Codex', device='Server', tool='Web', at=now-4)
            self.assertEqual(signals(), [codex, dict(agent='HAL', device='Server', tool='Web', at=now-3)])
            request['started_at'] = at(2)
            self.assertEqual(signals(), [codex])

    def test_progress_is_filtered_and_distinct_from_codex(self):
        now = 1797350400
        def at(age):
            return datetime.fromtimestamp(now-age, timezone.utc).isoformat()
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)/'2026/12/15'
            directory.mkdir(parents=True)
            for session in ['private', 'other']:
                path = directory/f'rollout-{session}.jsonl'
                payload = {'type': 'function_call', 'name': 'exec_command',
                           'arguments': json.dumps({'cmd':'python3 -m pytest private'})}
                path.write_text('incomplete\n'+json.dumps({'type':'response_item','timestamp':at(4),
                    'payload':payload})+'\n'+json.dumps({'type':'response_item','timestamp':at(2),
                    'payload':{'type':'web_search_call' if session=='private' else 'message'}}))
                os.utime(path, (now, now))
            progress = {'active':[{'started_at':at(30),'session_id':'private','events':[
                {'summary':'Discord request accepted','at':at(30)},
                {'summary':'Searching the web','at':at(41)},
                {'summary':'Calling tool','at':at(-1)},
                {'summary':'private','at':at(0)},
                {'summary':'Running shell command','at':at(8),'detail':'cat private'},
                {'summary':'Running shell command','at':at(6),'detail':'echo private'}]}]}
            result = display.signals(progress,Path(tmp),now,True,now-60,timestamp)
            self.assertEqual(result,[dict(agent=a,tool=t,device='Server',at=now-s)
                for a,t,s in [('HAL','Discord',30),('HAL','Development',6),('Codex','Tests',4)]])
            for ready,started in [(False,None),(True,now-10)]:
                self.assertEqual(display.signals(progress,Path(tmp),now,ready,started,timestamp),result[-1:])

    def test_readings_and_missing_proc(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(display.measurements(root),{})
            (root/'meminfo').write_text('MemTotal: 8388608 kB\nMemAvailable: 3145728 kB\n')
            with patch.object(display,'counters',side_effect=[(2,200,100,{'en0':(0,0)}),
                    (3,300,175,{'en0':(125000,250000)})]), patch.object(display.time,'sleep'):
                self.assertEqual(display.measurements(root),dict(ram_used_gib=5,ram_total_gib=8,
                    cpu_percent=25,down_mbps=1,up_mbps=2))

    def test_no_commands_in_prose(self):
        self.assertEqual(display.command_category('echo "pytest"'), 'Development')
        self.assertEqual(display.command_category("/bin/bash -lc 'pytest -q'"), 'Tests')


class TurnTests(unittest.TestCase):
    def test_parallel_and_quiet_turns(self):
        from scripts import watch_activity as live
        with tempfile.TemporaryDirectory() as tmp, patch.object(live.feed, 'BOT_DATA', Path(tmp)):
            root = Path(tmp)
            folder = root/'2026/12/15'
            folder.mkdir(parents=True)
            path = folder/'rollout-example.jsonl'
            now = 1797350400
            at = datetime.fromtimestamp(now, timezone.utc).isoformat()
            turns = live.Turns()
            def state(delta=0):
                return live.status(turns, now+delta, root)['running']
            def record(kind, age):
                with path.open('a') as f:
                    f.write(json.dumps({'timestamp':at,'type':'event_msg','payload':{'type':kind}})+'\n')
                os.utime(path, (now+age,now+age))
            def hal(active):
                (root/'hal-heartbeat.json').write_text(json.dumps({'ready':True,'timestamp':now}))
                (root/'live-progress.json').write_text(json.dumps({'active':[{'started_at':at}] if active else []}))
            hal(True)
            self.assertEqual(state(),['HAL'])
            record('task_started',0)
            self.assertEqual(state(),['HAL','Codex'])
            hal(False)
            self.assertEqual(state(2),['Codex'])
            path.write_text('x'*270000+'\n')
            os.utime(path,(now+3,now+3))
            self.assertEqual(state(90),['Codex'])
            record('task_complete',91)
            self.assertEqual(state(91),[])
            record('task_started',92)
            self.assertEqual(state(92),['Codex'])
            record('turn_aborted',93)
            self.assertEqual(state(93),[])
            hal(True)
            self.assertEqual(state(94),[])
