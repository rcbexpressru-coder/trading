import sqlite3
import json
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
CREATE TABLE IF NOT EXISTS funding_rates (
 symbol TEXT NOT NULL, funding_time TEXT NOT NULL, funding_rate REAL NOT NULL,
 mark_price REAL, rate_type TEXT,
 PRIMARY KEY(symbol, funding_time));
CREATE TABLE IF NOT EXISTS open_interest_history (
 symbol TEXT NOT NULL, period TEXT NOT NULL, timestamp TEXT NOT NULL,
 sum_open_interest REAL, sum_open_interest_value REAL,
 PRIMARY KEY(symbol, period, timestamp));
CREATE TABLE IF NOT EXISTS liquidation_events (
 symbol TEXT NOT NULL, order_id TEXT NOT NULL, event_time TEXT NOT NULL,
 side TEXT NOT NULL, order_type TEXT, status TEXT, original_qty REAL,
 average_price REAL, notional_usd REAL,
 PRIMARY KEY(symbol, order_id));
CREATE INDEX IF NOT EXISTS idx_liquidation_time ON liquidation_events(event_time);
CREATE TABLE IF NOT EXISTS intelligence_memory (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 symbol TEXT NOT NULL, timeframe TEXT NOT NULL, source_close_time TEXT NOT NULL,
 observed_at TEXT NOT NULL, close REAL NOT NULL, ema20 REAL, ema50 REAL, ema200 REAL,
 rsi14 REAL, atr14_pct REAL, return_1h_pct REAL, return_24h_pct REAL,
 volume_ratio REAL, regime TEXT NOT NULL, events_json TEXT NOT NULL,
 UNIQUE(symbol, timeframe, source_close_time));
CREATE INDEX IF NOT EXISTS idx_memory_symbol_time ON intelligence_memory(symbol, timeframe, source_close_time);

CREATE TABLE IF NOT EXISTS anomaly_events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, source_time TEXT NOT NULL,
 first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL, level TEXT NOT NULL,
 score INTEGER NOT NULL, coverage INTEGER NOT NULL, explanation TEXT NOT NULL,
 components_json TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
 UNIQUE(symbol, source_time));
CREATE TABLE IF NOT EXISTS shadow_observations (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 symbol TEXT NOT NULL, timeframe TEXT NOT NULL, source_close_time TEXT NOT NULL,
 recorded_at TEXT NOT NULL, close REAL NOT NULL, context TEXT NOT NULL,
 schema_version TEXT NOT NULL, payload_json TEXT NOT NULL,
 UNIQUE(symbol, timeframe, source_close_time));
CREATE INDEX IF NOT EXISTS idx_shadow_symbol_time
 ON shadow_observations(symbol, timeframe, source_close_time);
CREATE TABLE IF NOT EXISTS research_hypotheses (
 id TEXT PRIMARY KEY, version INTEGER NOT NULL, title TEXT NOT NULL,
 hypothesis TEXT NOT NULL, rationale TEXT NOT NULL, falsification TEXT NOT NULL,
 dataset TEXT NOT NULL, horizon TEXT NOT NULL, cost_assumptions TEXT NOT NULL,
 status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 UNIQUE(id, version));
CREATE TABLE IF NOT EXISTS research_decisions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, hypothesis_id TEXT NOT NULL,
 version INTEGER NOT NULL, decision TEXT NOT NULL, evidence_json TEXT NOT NULL,
 decided_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS intelligence_snapshots (
 id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, timeframe TEXT NOT NULL,
 source_close_time TEXT NOT NULL, captured_at TEXT NOT NULL, schema_version TEXT NOT NULL,
 payload_json TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
 UNIQUE(symbol,timeframe,source_close_time));
CREATE INDEX IF NOT EXISTS idx_intelligence_snapshot_time
 ON intelligence_snapshots(symbol,timeframe,source_close_time);
CREATE TABLE IF NOT EXISTS research_experiments (
 experiment_id TEXT PRIMARY KEY, hypothesis_id TEXT NOT NULL, hypothesis_version INTEGER NOT NULL,
 created_at TEXT NOT NULL, strategy_name TEXT NOT NULL, strategy_version TEXT NOT NULL,
 code_revision TEXT NOT NULL, timeframe TEXT NOT NULL, horizon TEXT NOT NULL,
 cost_assumptions TEXT NOT NULL, parameters_json TEXT NOT NULL,
 dataset_manifest_json TEXT NOT NULL, dataset_manifest_sha256 TEXT NOT NULL,
 metrics_json TEXT NOT NULL, status TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_research_experiments_hypothesis
 ON research_experiments(hypothesis_id,hypothesis_version,created_at);
CREATE TABLE IF NOT EXISTS collector_health (
 service TEXT NOT NULL, source TEXT NOT NULL, symbol TEXT NOT NULL DEFAULT '',
 timeframe TEXT NOT NULL DEFAULT '', last_observed_at TEXT NOT NULL,
 last_success_at TEXT, status TEXT NOT NULL, latency_ms REAL,
 success_count INTEGER NOT NULL DEFAULT 0, failure_count INTEGER NOT NULL DEFAULT 0,
 consecutive_failures INTEGER NOT NULL DEFAULT 0, detail TEXT NOT NULL DEFAULT '',
 PRIMARY KEY(service,source,symbol,timeframe));
CREATE INDEX IF NOT EXISTS idx_collector_health_observed ON collector_health(last_observed_at);
"""


def _utc_iso(milliseconds):
    return pd.to_datetime(int(milliseconds), unit="ms", utc=True).isoformat()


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


    def save_intelligence_memory(self, record):
        """Persist one immutable, closed-candle intelligence observation idempotently."""
        values = (
            record["symbol"], record["timeframe"], str(record["source_close_time"]),
            str(record["observed_at"]), float(record["close"]),
            record.get("ema20"), record.get("ema50"), record.get("ema200"),
            record.get("rsi14"), record.get("atr14_pct"),
            record.get("return_1h_pct"), record.get("return_24h_pct"),
            record.get("volume_ratio"), record["regime"],
            json.dumps(record.get("events", []), separators=(",", ":")),
        )
        with self.connect() as c:
            c.execute(
                """INSERT OR IGNORE INTO intelligence_memory
                (symbol,timeframe,source_close_time,observed_at,close,ema20,ema50,ema200,
                 rsi14,atr14_pct,return_1h_pct,return_24h_pct,volume_ratio,regime,events_json)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", values,
            )

    def intelligence_memory(self, symbol=None, timeframe="1h", limit=5000):
        """Return the immutable observation ledger, oldest first."""
        query = "SELECT * FROM intelligence_memory WHERE timeframe=?"
        params = [timeframe]
        if symbol:
            query += " AND symbol=?"
            params.append(symbol)
        query += " ORDER BY source_close_time DESC LIMIT ?"
        params.append(int(limit))
        with self.connect() as c:
            frame = pd.read_sql_query(query, c, params=params)
        if not frame.empty:
            frame["source_close_time"] = pd.to_datetime(frame["source_close_time"], utc=True, errors="coerce")
            frame["observed_at"] = pd.to_datetime(frame["observed_at"], utc=True, errors="coerce")
            frame["events"] = frame["events_json"].map(lambda value: json.loads(value) if value else [])
            frame = frame.sort_values(["source_close_time", "symbol"]).reset_index(drop=True)
        return frame

    def save_liquidation_event(self, event):
        """Persist one observed public force-order stream event idempotently."""
        order = event.get("o", event)
        symbol = order.get("s")
        order_id = str(order.get("i", ""))
        if not symbol or not order_id:
            return
        qty = float(order.get("z") or order.get("q") or 0)
        price = float(order.get("ap") or order.get("p") or 0)
        timestamp = int(order.get("T") or event.get("E") or 0)
        if timestamp <= 0:
            return
        values = (
            symbol, order_id, _utc_iso(timestamp), str(order.get("S", "")).upper(),
            order.get("o"), order.get("X"), qty, price, qty * price,
        )
        with self.connect() as c:
            c.execute(
                """INSERT OR IGNORE INTO liquidation_events
                (symbol,order_id,event_time,side,order_type,status,original_qty,average_price,notional_usd)
                VALUES(?,?,?,?,?,?,?,?,?)""", values,
            )

    def liquidation_events(self, symbol, limit=1000):
        with self.connect() as c:
            return pd.read_sql_query(
                """SELECT * FROM (SELECT * FROM liquidation_events WHERE symbol=?
                ORDER BY event_time DESC LIMIT ?) ORDER BY event_time""",
                c, params=(symbol, int(limit)),
            )

    def save_funding_rates(self, records):
        rows = [
            (r["symbol"], _utc_iso(r["fundingTime"]), float(r["fundingRate"]),
             float(r["markPrice"]) if r.get("markPrice") not in (None, "") else None,
             r.get("rateType", "Regular"))
            for r in records
        ]
        if not rows:
            return
        with self.connect() as c:
            c.executemany(
                """INSERT OR REPLACE INTO funding_rates
                (symbol,funding_time,funding_rate,mark_price,rate_type) VALUES(?,?,?,?,?)""",
                rows,
            )

    def save_open_interest_history(self, records, period="1h"):
        rows = [
            (r["symbol"], period, _utc_iso(r["timestamp"]),
             float(r["sumOpenInterest"]),
             float(r["sumOpenInterestValue"]) if r.get("sumOpenInterestValue") not in (None, "") else None)
            for r in records
        ]
        if not rows:
            return
        with self.connect() as c:
            c.executemany(
                """INSERT OR REPLACE INTO open_interest_history
                (symbol,period,timestamp,sum_open_interest,sum_open_interest_value)
                VALUES(?,?,?,?,?)""",
                rows,
            )


    def sync_anomaly_events(self, records, symbols, observed_at=None):
        """Persist current alerts and mark prior events inactive when no longer present."""
        observed = observed_at or datetime.now(timezone.utc).isoformat()
        symbols = list(dict.fromkeys(symbols))
        if not symbols:
            return
        placeholders = ",".join("?" for _ in symbols)
        with self.connect() as c:
            c.execute(f"UPDATE anomaly_events SET active=0 WHERE symbol IN ({placeholders})", symbols)
            for record in records:
                result = record["result"]
                components = json.dumps(result.get("components", []), separators=(",", ":"))
                c.execute(
                    """INSERT INTO anomaly_events
                    (symbol,source_time,first_seen_at,last_seen_at,level,score,coverage,explanation,components_json,active)
                    VALUES(?,?,?,?,?,?,?,?,?,1)
                    ON CONFLICT(symbol,source_time) DO UPDATE SET
                    last_seen_at=excluded.last_seen_at, level=excluded.level, score=excluded.score,
                    coverage=excluded.coverage, explanation=excluded.explanation,
                    components_json=excluded.components_json, active=1""",
                    (record["symbol"], str(record["source_time"]), observed, observed,
                     result["level"], int(result["score"]), int(result["coverage"]),
                     result["explanation"], components),
                )

    def anomaly_events(self, limit=200, active_only=False):
        """Return recent persisted anomaly events, newest first."""
        query = "SELECT * FROM anomaly_events"
        if active_only:
            query += " WHERE active=1"
        query += " ORDER BY last_seen_at DESC LIMIT ?"
        with self.connect() as c:
            frame = pd.read_sql_query(query, c, params=(int(limit),))
        if not frame.empty:
            frame["components"] = frame["components_json"].map(lambda value: json.loads(value) if value else [])
            frame["active"] = frame["active"].astype(bool)
        return frame

    def candles(self, symbol, timeframe, limit=300):
        with self.connect() as c:
            df = pd.read_sql_query(
                "SELECT * FROM (SELECT * FROM candles WHERE symbol=? AND timeframe=? ORDER BY open_time DESC LIMIT ?) ORDER BY open_time",
                c, params=(symbol,timeframe,limit))
        if not df.empty:
            df["open_time"] = pd.to_datetime(df["open_time"], utc=True)
        return df


    def snapshot_history(self, symbol, limit=100):
        """Return recent raw public quote snapshots for historical liquidity comparisons."""
        with self.connect() as c:
            frame = pd.read_sql_query(
                """SELECT * FROM (SELECT * FROM snapshots WHERE symbol=?
                ORDER BY id DESC LIMIT ?) ORDER BY id""",
                c, params=(symbol, int(limit)),
            )
        return frame

    def snapshots(self):
        with self.connect() as c:
            return pd.read_sql_query(
                "SELECT s.* FROM snapshots s JOIN (SELECT symbol,MAX(id) id FROM snapshots GROUP BY symbol) x ON s.id=x.id",
                c)

    def funding_history(self, symbol, limit=500):
        with self.connect() as c:
            df = pd.read_sql_query(
                """SELECT * FROM (SELECT * FROM funding_rates WHERE symbol=?
                ORDER BY funding_time DESC LIMIT ?) ORDER BY funding_time""",
                c, params=(symbol, limit))
        if not df.empty:
            df["funding_time"] = pd.to_datetime(df["funding_time"], format="ISO8601", utc=True)
        return df

    def open_interest_history(self, symbol, period="1h", limit=500):
        with self.connect() as c:
            df = pd.read_sql_query(
                """SELECT * FROM (SELECT * FROM open_interest_history
                WHERE symbol=? AND period=? ORDER BY timestamp DESC LIMIT ?)
                ORDER BY timestamp""",
                c, params=(symbol, period, limit))
        if not df.empty:
            df["timestamp"] = pd.to_datetime(df["timestamp"], format="ISO8601", utc=True)
        return df


    def register_hypothesis(self, record):
        """Append a versioned hypothesis; never overwrite an existing version."""
        with self.connect() as c:
            c.execute(
                """INSERT OR IGNORE INTO research_hypotheses
                (id,version,title,hypothesis,rationale,falsification,dataset,horizon,
                 cost_assumptions,status,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (record["id"], int(record["version"]), record["title"], record["hypothesis"],
                 record["rationale"], record["falsification"], record["dataset"],
                 record["horizon"], record["cost_assumptions"], record.get("status","REGISTERED"),
                 record["created_at"], record["updated_at"]),
            )

    def research_hypotheses(self):
        with self.connect() as c:
            return pd.read_sql_query(
                "SELECT * FROM research_hypotheses ORDER BY updated_at DESC, id, version", c
            )

    def record_research_decision(self, hypothesis_id, version, decision, evidence):
        with self.connect() as c:
            c.execute(
                "INSERT INTO research_decisions(hypothesis_id,version,decision,evidence_json,decided_at) VALUES(?,?,?,?,?)",
                (hypothesis_id, int(version), decision,
                 json.dumps(evidence, sort_keys=True, separators=(",",":")),
                 datetime.now(timezone.utc).isoformat()),
            )

    def research_decisions(self, hypothesis_id=None):
        query = "SELECT * FROM research_decisions"
        params = ()
        if hypothesis_id:
            query += " WHERE hypothesis_id=?"
            params = (hypothesis_id,)
        query += " ORDER BY decided_at DESC"
        with self.connect() as c:
            frame = pd.read_sql_query(query, c, params=params)
        if not frame.empty:
            frame["evidence"] = frame["evidence_json"].map(lambda x: json.loads(x) if x else {})
        return frame

    def save_intelligence_snapshot(self, record):
        """Store a deterministic, immutable source/evidence snapshot and digest."""
        payload = json.dumps(record["payload"], sort_keys=True, separators=(",",":"), allow_nan=False)
        import hashlib
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        with self.connect() as c:
            cursor = c.execute(
                """INSERT OR IGNORE INTO intelligence_snapshots
                (symbol,timeframe,source_close_time,captured_at,schema_version,payload_json,payload_sha256)
                VALUES(?,?,?,?,?,?,?)""",
                (record["symbol"],record["timeframe"],str(record["source_close_time"]),
                 str(record["captured_at"]),record["schema_version"],payload,digest),
            )
            if cursor.rowcount == 0:
                existing = c.execute(
                    """SELECT payload_json,payload_sha256 FROM intelligence_snapshots
                    WHERE symbol=? AND timeframe=? AND source_close_time=?""",
                    (record["symbol"],record["timeframe"],str(record["source_close_time"])),
                ).fetchone()
                if existing is None:
                    raise RuntimeError("Snapshot insert was ignored but the immutable row could not be retrieved.")
                stored_payload, stored_digest = existing
                stored_actual = hashlib.sha256(stored_payload.encode("utf-8")).hexdigest()
                if stored_actual != stored_digest:
                    raise RuntimeError("Existing immutable snapshot failed its stored SHA-256 integrity check.")
                # The first capture for a source candle is immutable. Return the
                # digest actually persisted, not the digest of a later ignored
                # payload assembled from newer auxiliary observations.
                return stored_digest
        return digest

    def intelligence_snapshots(self, symbol=None, timeframe="1h", limit=5000):
        query = "SELECT * FROM intelligence_snapshots WHERE timeframe=?"
        params = [timeframe]
        if symbol:
            query += " AND symbol=?"
            params.append(symbol)
        query += " ORDER BY source_close_time DESC LIMIT ?"
        params.append(int(limit))
        with self.connect() as c:
            frame = pd.read_sql_query(query,c,params=params)
        if not frame.empty:
            frame["source_close_time"] = pd.to_datetime(frame["source_close_time"],utc=True,errors="coerce")
            frame["captured_at"] = pd.to_datetime(frame["captured_at"],utc=True,errors="coerce")
            frame["payload"] = frame["payload_json"].map(lambda x: json.loads(x) if x else {})
        return frame

    def register_research_experiment(self, record):
        """Append one immutable experiment manifest; duplicate IDs are ignored."""
        with self.connect() as c:
            c.execute(
                """INSERT OR IGNORE INTO research_experiments
                (experiment_id,hypothesis_id,hypothesis_version,created_at,strategy_name,
                 strategy_version,code_revision,timeframe,horizon,cost_assumptions,
                 parameters_json,dataset_manifest_json,dataset_manifest_sha256,metrics_json,status)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (record["experiment_id"],record["hypothesis_id"],int(record["hypothesis_version"]),
                 record["created_at"],record["strategy_name"],record["strategy_version"],
                 record["code_revision"],record["timeframe"],record["horizon"],
                 record["cost_assumptions"],
                 json.dumps(record["parameters"],sort_keys=True,separators=(",",":"),allow_nan=False),
                 json.dumps(record["dataset_manifest"],sort_keys=True,separators=(",",":"),allow_nan=False),
                 record["dataset_manifest_sha256"],
                 json.dumps(record.get("metrics",{}),sort_keys=True,separators=(",",":"),allow_nan=False),
                 record.get("status","REGISTERED")),
            )

    def research_experiments(self, hypothesis_id=None):
        query = "SELECT * FROM research_experiments"
        params = ()
        if hypothesis_id:
            query += " WHERE hypothesis_id=?"
            params = (hypothesis_id,)
        query += " ORDER BY created_at DESC"
        with self.connect() as c:
            frame = pd.read_sql_query(query,c,params=params)
        for column, target in (("parameters_json","parameters"),("dataset_manifest_json","dataset_manifest"),("metrics_json","metrics")):
            if not frame.empty:
                frame[target] = frame[column].map(lambda value: json.loads(value) if value else {})
        return frame

    def save_shadow_observation(self, record):
        """Persist an immutable prospective intelligence observation exactly once."""
        payload = json.dumps(record.get("payload", {}), separators=(",", ":"), sort_keys=True)
        with self.connect() as c:
            c.execute(
                """INSERT OR IGNORE INTO shadow_observations
                (symbol,timeframe,source_close_time,recorded_at,close,context,schema_version,payload_json)
                VALUES(?,?,?,?,?,?,?,?)""",
                (record["symbol"], record["timeframe"], str(record["source_close_time"]),
                 str(record["recorded_at"]), float(record["close"]), str(record["context"]),
                 str(record.get("payload", {}).get("schema_version", "unknown")), payload),
            )

    def shadow_observations(self, symbol=None, timeframe="1h", limit=5000):
        query = "SELECT * FROM shadow_observations WHERE timeframe=?"
        params = [timeframe]
        if symbol:
            query += " AND symbol=?"
            params.append(symbol)
        query += " ORDER BY source_close_time DESC LIMIT ?"
        params.append(int(limit))
        with self.connect() as c:
            frame = pd.read_sql_query(query, c, params=params)
        if not frame.empty:
            frame["source_close_time"] = pd.to_datetime(frame["source_close_time"], utc=True, errors="coerce")
            frame["recorded_at"] = pd.to_datetime(frame["recorded_at"], utc=True, errors="coerce")
            frame["payload"] = frame["payload_json"].map(
                lambda value: json.loads(value) if value else {}
            )
        return frame


    def record_collector_health(self, service, source, status, latency_ms=None,
                                symbol=None, timeframe=None, detail=""):
        """Upsert bounded per-source telemetry; never store credentials or raw payloads."""
        observed=datetime.now(timezone.utc).isoformat()
        symbol=str(symbol or ""); timeframe=str(timeframe or "")
        status=str(status).upper(); success=status=="OK"
        with self.connect() as c:
            c.execute(
                """INSERT INTO collector_health
                (service,source,symbol,timeframe,last_observed_at,last_success_at,status,latency_ms,
                 success_count,failure_count,consecutive_failures,detail)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(service,source,symbol,timeframe) DO UPDATE SET
                last_observed_at=excluded.last_observed_at,
                last_success_at=CASE WHEN excluded.status='OK' THEN excluded.last_success_at ELSE collector_health.last_success_at END,
                status=excluded.status,latency_ms=excluded.latency_ms,
                success_count=collector_health.success_count+excluded.success_count,
                failure_count=collector_health.failure_count+excluded.failure_count,
                consecutive_failures=CASE WHEN excluded.status='OK' THEN 0 ELSE collector_health.consecutive_failures+1 END,
                detail=excluded.detail""",
                (str(service),str(source),symbol,timeframe,observed,observed if success else None,status,
                 float(latency_ms) if latency_ms is not None else None,1 if success else 0,0 if success else 1,0 if success else 1,str(detail)[:500]),
            )

    def collector_health(self, service=None):
        query="SELECT * FROM collector_health"; params=()
        if service:
            query+=" WHERE service=?"; params=(service,)
        query+=" ORDER BY source,symbol,timeframe"
        with self.connect() as c:
            return pd.read_sql_query(query,c,params=params)
