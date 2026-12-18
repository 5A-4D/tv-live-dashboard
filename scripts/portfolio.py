"""Select a bounded, read-only summary from the local simulation."""
from contextlib import closing
from datetime import datetime
import math
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

BOOK = Path.home() / 'Projects/news-paper-trader/state/paper.sqlite'


def summary(now, path=BOOK):
    et = datetime.fromtimestamp(now, ZoneInfo('America/New_York'))
    try:
        # One statement pins both rows to the same commit. Never export stories,
        # trade records, holdings, account metadata or compressed feed payloads.
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=.25)) as db:
            db.execute('PRAGMA query_only=ON')
            row = db.execute("""
                SELECT ts, equity, realized, unrealized,
                       json_extract(data, '$.config.balance'),
                       json_extract(data, '$.status'),
                       json_extract(data, ?),
                       (SELECT count(*) FROM json_each(data, '$.events')
                          WHERE type='object' AND json_extract(value, '$.status')='pending'),
                       json_array_length(data, '$.trades'),
                       (SELECT count(*) FROM json_each(data, '$.trades')
                          WHERE json_extract(value, '$.closed') IS NULL),
                       EXISTS(SELECT 1 FROM json_each(data, '$.trades')
                          WHERE json_extract(value, '$.warning') IS NOT NULL
                            AND json_extract(value, '$.closed') IS NULL)
                  FROM experiment JOIN samples ON ts=json_extract(data, '$.updated')
                 WHERE experiment.id=1
            """, ('$.config.sessions."' + et.date().isoformat() + '"',)).fetchone()
        if not row:
            return {'available': False}
        ts, equity, realized, unrealized, start, state, end, pending, trades, opened, warning = row
        if (not all(math.isfinite(v) for v in (ts, equity, realized, unrealized, start))
                or not 0 < ts <= now+5 or start <= 0 or not 0 <= opened <= trades
                or state not in ('monitoring', 'running', 'complete')
                or abs(equity - start - realized - unrealized) > .011):
            return {'available': False}
        in_session = bool(end and '09:30' <= et.strftime('%H:%M') < end)
        return {'available': True, 'checked_at': ts, 'equity': equity, 'start': start,
                'realized': realized, 'unrealized': unrealized, 'trades': trades,
                'pending': pending, 'open': opened, 'state': state, 'stale_marks': bool(warning),
                'max_age': 180 if in_session else 660}
    except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError):
        return {'available': False}
