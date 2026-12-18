"""Only synthetic simulations are used in these tests."""
from contextlib import closing
from datetime import datetime
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from zoneinfo import ZoneInfo

spec = importlib.util.spec_from_file_location('portfolio', Path(__file__).resolve().parents[1] / 'scripts/portfolio.py')
portfolio = importlib.util.module_from_spec(spec)
spec.loader.exec_module(portfolio)
NOW = datetime(2026,12,18,11,tzinfo=ZoneInfo('America/New_York')).timestamp()


class PortfolioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'paper.sqlite'

    def create(self, equity=10015.5):
        data = {'updated':NOW, 'status':'running',
                'events':{'do_not_publish':'secret', 'a':{'status':'pending','symbol':'private'},
                          'b':{'status':'pending'}, 'c':{'status':'pending'},
                          'd':{'status':'traded'}, 'e':{'status':'skipped'}},
                'config':{'balance':10000,'sessions':{'2026-12-18':'16:00'}},
                'trades':[{'closed':NOW,'symbol':'private'}, {'warning':'stale'}]}
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE samples (ts INTEGER PRIMARY KEY,equity REAL,realized REAL,unrealized REAL)')
            db.execute('CREATE TABLE experiment (id INTEGER PRIMARY KEY,data TEXT)')
            db.execute('INSERT INTO samples VALUES(?,?,20,-4.5)', (NOW,equity))
            db.execute('INSERT INTO experiment VALUES(1,?)', (json.dumps(data),))

    def test_summary_restricted_and_freshness(self):
        self.create()
        original=self.path.read_bytes()
        self.assertEqual(portfolio.summary(NOW,self.path),
            {'available':True,'checked_at':NOW,'start':10000,'equity':10015.5,'realized':20,
             'unrealized':-4.5,'pending':3,'trades':2,'open':1,'state':'running','stale_marks':True,'max_age':180})
        self.assertEqual(portfolio.summary(NOW+86400,self.path)['max_age'],660)
        self.assertEqual(self.path.read_bytes(),original)

    def test_missing_malformed_or_inconsistent_books(self):
        self.assertEqual(portfolio.summary(NOW,self.path),{'available':False})
        self.assertFalse(self.path.exists())
        self.create(20000)
        self.assertEqual(portfolio.summary(NOW,self.path),{'available':False})
        self.path.write_text('not a database')
        self.assertEqual(portfolio.summary(NOW,self.path),{'available':False})
