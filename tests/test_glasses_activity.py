import unittest
from scripts.watch_activity import glasses_activity

class GlassesActivityTests(unittest.TestCase):
    def test_fixed_category_and_freshness(self):
        value={'running':True,'at':99,'updated':100,'private':'ignored'}
        self.assertEqual(glasses_activity(value,101),(True,[
            {'agent':'Codex','device':'Server','tool':'MemoMind','at':99}]))
        self.assertEqual(glasses_activity(value,107),(False,[]))
        self.assertEqual(glasses_activity({},100),(False,[]))
        self.assertEqual(glasses_activity({'running':False,'at':99,'updated':100},101)[0],False)

    def test_glasses_running_routes_only_to_codex(self):
        from unittest.mock import patch
        from scripts import watch_activity as watcher
        class Turns:
            active = set()
            def events(self, *args):
                return []
        def read(path):
            if path.name == 'activity.json':
                return {'running':True,'at':99,'updated':100}
            return {}
        with patch.object(watcher.feed, 'read_json', side_effect=read):
            result = watcher.status(Turns(), 101, None)
        self.assertEqual(result['running'], ['Codex'])
        self.assertEqual([s['agent'] for s in result['signals']], ['Codex'])
