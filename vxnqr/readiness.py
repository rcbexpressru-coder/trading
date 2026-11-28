"""Stage 40: local research-system readiness checks."""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

from vxnqr.operational import build_operational_report

TIMEFRAME_SECONDS = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400}
REQUIRED_TABLES = {
    "candles", "snapshots", "funding_rates", "open_interest_history",
    "liquidation_events", "intelligence_memory", "shadow_observations",
    "intelligence_snapshots", "collector_health",
}


def build_readiness_report(store, symbols, timeframes, now=None, minimum_candles=205):
    """Inspect local SQLite integrity, closed-candle coverage and collector telemetry."""
    now = pd.Timestamp(now or datetime.now(timezone.utc))
    now = now.tz_localize("UTC") if now.tzinfo is None else now.tz_convert("UTC")
    now_iso = now.isoformat()

    with store.connect() as connection:
        integrity = str(connection.execute("PRAGMA quick_check").fetchone()[0])
        tables = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        table_missing = sorted(REQUIRED_TABLES - tables)
        rows = []
        for symbol in sorted(set(symbols)):
            for timeframe in timeframes:
                seconds = TIMEFRAME_SECONDS.get(timeframe)
                if seconds is None:
                    continue

                # Binance returns the currently forming candle as well as closed
                # candles. Only count rows whose close_time is at/before the
                # report cutoff; otherwise a partial candle can satisfy history
                # requirements or make a future close_time appear fresh.
                result = connection.execute(
                    """
                    SELECT
                        COUNT(*),
                        SUM(CASE WHEN julianday(close_time) <= julianday(?) THEN 1 ELSE 0 END),
                        MAX(CASE WHEN julianday(close_time) <= julianday(?) THEN close_time END)
                    FROM candles
                    WHERE symbol=? AND timeframe=?
                    """,
                    (now_iso, now_iso, symbol, timeframe),
                ).fetchone()
                stored_count = int(result[0] or 0)
                count = int(result[1] or 0)
                latest = pd.to_datetime(result[2], utc=True, errors="coerce")
                age = (now - latest).total_seconds() if pd.notna(latest) else None
                stale_limit = max(seconds * 3, 900)

                if stored_count == 0:
                    state = "MISSING"
                elif count < minimum_candles:
                    state = "INSUFFICIENT_HISTORY"
                elif age is None or age > stale_limit:
                    state = "STALE"
                else:
                    state = "READY"

                rows.append({
                    "symbol": symbol,
                    "timeframe": timeframe,
                    "candles": count,
                    "stored_candles_including_open": stored_count,
                    "latest_close_time": latest.isoformat() if pd.notna(latest) else None,
                    "age_minutes": round(age / 60, 1) if age is not None else None,
                    "stale_limit_minutes": round(stale_limit / 60, 1),
                    "state": state,
                })

        evidence_count = 0
        if "intelligence_snapshots" in tables:
            evidence_count = int(connection.execute(
                "SELECT COUNT(*) FROM intelligence_snapshots WHERE schema_version='stage30-evidence-v1'"
            ).fetchone()[0])

    health_records = store.collector_health() if "collector_health" in tables else []
    health = build_operational_report(health_records, now=now)
    if integrity.lower() != "ok" or table_missing:
        status = "BLOCKED"
    elif rows and all(row["state"] == "READY" for row in rows):
        status = "READY" if health["status"] == "HEALTHY" else "READY_WITH_WARNINGS"
    else:
        status = "NOT_READY"

    return {
        "schema_version": "stage40-readiness-v1",
        "status": status,
        "sqlite_integrity": integrity,
        "missing_tables": table_missing,
        "symbol_timeframe_count": len(rows),
        "ready_pairs": sum(row["state"] == "READY" for row in rows),
        "missing_pairs": sum(row["state"] == "MISSING" for row in rows),
        "insufficient_pairs": sum(row["state"] == "INSUFFICIENT_HISTORY" for row in rows),
        "stale_pairs": sum(row["state"] == "STALE" for row in rows),
        "stage30_evidence_bundles": evidence_count,
        "collector_health": health,
        "coverage": rows,
        "limitations": [
            "READY means local storage and selected closed-candle coverage meet these checks; it is not trading approval or an exchange-availability guarantee.",
            "Open/incomplete exchange candles are excluded from history counts and freshness checks.",
            "SQLite quick_check is a structural check, not a backup or disaster-recovery test.",
            "Stage 30 evidence is counted, not fully replay-verified here; use Stage 37 for digest and temporal checks.",
            "No account credentials, private endpoints, orders, forecasts or execution are used.",
        ],
    }
