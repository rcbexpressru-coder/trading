import sqlite3
from pathlib import Path
from datetime import datetime, timezone
import pandas as pd

SCHEMA = """
CREATE TABLE IF NOT EXISTS candles (
 symbol TEXT, timeframe TEXT, open_time TEXT, close_time TEXT,
 open REAL, high REAL, low REAL, close REAL, volume REAL, quote_volume REAL,
 trade_count INTEGER, taker_buy_base REAL, taker_buy_quote REAL,
 PRIMARY KEY(symbol,timeframe,open_time));
CREATE TABLE IF NOT EXISTS snapshots (
 id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, captured_at TEXT,
 mark_price REAL, index_price REAL, funding_rate REAL,
 best_bid REAL, best_ask REAL, bid_qty REAL, ask_qty REAL,
 open_interest REAL, basis_bps REAL);
"""

class MarketStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as c:
            c.executescript(SCHEMA)
            existing = {row[1] for row in c.execute("PRAGMA table_info(snapshots)")}
            if "open_interest" not in existing:
                c.execute("ALTER TABLE snapshots ADD COLUMN open_interest REAL")
            if "basis_bps" not in existing:
                c.execute("ALTER TABLE snapshots ADD COLUMN basis_bps REAL")

    def connect(self):
        return sqlite3.connect(self.path, timeout=20)

    def save_candles(self, df):
        if df.empty:
            return
        cols = ["symbol","timeframe","open_time","close_time","open","high","low",
                "close","volume","quote_volume","trade_count","taker_buy_base","taker_buy_quote"]
        rows = []
        for r in df[cols].itertuples(index=False, name=None):
            v = list(r)
            v[2], v[3] = v[2].isoformat(), v[3].isoformat()
            rows.append(tuple(v))
        sql = f"INSERT OR REPLACE INTO candles ({','.join(cols)}) VALUES ({','.join(['?']*len(cols))})"
        with self.connect() as c:
            c.executemany(sql, rows)

    def save_snapshot(self, symbol, premium, depth, open_interest=None):
        bids, asks = depth.get("bids", []), depth.get("asks", [])
        bid = max(((float(p),float(q)) for p,q in bids), default=(None,None))
        ask = min(((float(p),float(q)) for p,q in asks), default=(None,None))
        mark = float(premium["markPrice"])
        index = float(premium["indexPrice"])
        oi = float(open_interest["openInterest"]) if open_interest is not None else None
        basis_bps = ((mark - index) / index * 10000) if index else None
        vals = (symbol, datetime.now(timezone.utc).isoformat(), mark, index,
                float(premium["lastFundingRate"]), bid[0], ask[0], bid[1], ask[1], oi, basis_bps)
        with self.connect() as c:
            c.execute("INSERT INTO snapshots(symbol,captured_at,mark_price,index_price,funding_rate,best_bid,best_ask,bid_qty,ask_qty,open_interest,basis_bps) VALUES(?,?,?,?,?,?,?,?,?,?,?)", vals)

    def candles(self, symbol, timeframe, limit=300):
        with self.connect() as c:
            df = pd.read_sql_query(
                "SELECT * FROM (SELECT * FROM candles WHERE symbol=? AND timeframe=? ORDER BY open_time DESC LIMIT ?) ORDER BY open_time",
                c, params=(symbol,timeframe,limit))
        if not df.empty:
            df["open_time"] = pd.to_datetime(df["open_time"], utc=True)
        return df

    def snapshots(self):
        with self.connect() as c:
            return pd.read_sql_query(
                "SELECT s.* FROM snapshots s JOIN (SELECT symbol,MAX(id) id FROM snapshots GROUP BY symbol) x ON s.id=x.id",
                c)
