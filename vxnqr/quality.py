from datetime import datetime, timezone

import pandas as pd


TIMEFRAME_SECONDS = {
    "1m": 60, "3m": 180, "5m": 300, "15m": 900,
    "30m": 1800, "1h": 3600, "2h": 7200, "4h": 14400,
    "6h": 21600, "8h": 28800, "12h": 43200, "1d": 86400,
}


def _utc(value):
    stamp = pd.Timestamp(value)
    return stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")


def _source_row(name, count, latest, now, stale_after_seconds, scope):
    if not count or latest is None:
        age = None
        status = "NO_DATA"
    else:
        age = (now - _utc(latest)).total_seconds()
        if age < 0:
            status = "CLOCK_SKEW"
        else:
            status = "STALE" if age > stale_after_seconds else "FRESH"
    return {
        "source": name, "scope": scope, "records": int(count),
        "latest_observation_utc": _utc(latest).isoformat() if latest is not None else None,
        "age_minutes": round(age / 60, 1) if age is not None else None,
        "freshness_limit_minutes": round(stale_after_seconds / 60, 1),
        "status": status,
    }


def build_quality_report(store, symbols, timeframes, now=None):
    """Audit stored public-data coverage and freshness; never repairs or mutates data.

    Candle coverage and freshness are based only on candles whose close_time is
    at or before the report cutoff. Open/future and invalid-timestamp rows are
    surfaced separately rather than being counted as usable history.
    """
    now = _utc(now or datetime.now(timezone.utc))
    symbols = list(dict.fromkeys(str(s).upper() for s in symbols if s))
    timeframes = list(dict.fromkeys(str(t) for t in timeframes if t))
    rows = []
    gaps = []
    candle_pairs = 0
    present_pairs = 0
    open_or_future_candles = 0
    invalid_candle_timestamps = 0

    with store.connect() as connection:
        for symbol in symbols:
            for timeframe in timeframes:
                seconds = TIMEFRAME_SECONDS.get(timeframe)
                if seconds is None:
                    continue
                frame = pd.read_sql_query(
                    "SELECT open_time, close_time FROM candles WHERE symbol=? AND timeframe=? ORDER BY open_time",
                    connection, params=(symbol, timeframe),
                )
                candle_pairs += 1
                if frame.empty:
                    continue
                close_times = pd.to_datetime(frame["close_time"], utc=True, errors="coerce")
                invalid_count = int(close_times.isna().sum())
                closed_mask = close_times.notna() & (close_times <= now)
                closed = frame.loc[closed_mask].copy()
                closed_times = close_times.loc[closed_mask]
                future_count = int((close_times.notna() & (close_times > now)).sum())
                open_or_future_candles += future_count
                invalid_candle_timestamps += invalid_count
                latest = closed_times.max() if not closed_times.empty else None
                if not closed.empty:
                    present_pairs += 1

                source = _source_row(
                    f"candles:{symbol}:{timeframe}", len(closed), latest, now,
                    max(seconds * 3, 900), f"{symbol} {timeframe}",
                )
                source.update({
                    "stored_candles": int(len(frame)),
                    "open_or_future_candles": future_count,
                    "invalid_close_time_candles": invalid_count,
                })
                rows.append(source)

                opens = pd.to_datetime(closed["open_time"], utc=True, errors="coerce").dropna().sort_values()
                if len(opens) > 1:
                    deltas = opens.diff().dt.total_seconds().dropna()
                    gaps.append({
                        "symbol": symbol, "timeframe": timeframe,
                        "observed_gaps": int((deltas > seconds * 1.5).sum()),
                        "largest_gap_minutes": round(float(max(0, deltas.max() - seconds) / 60), 1),
                    })

        definitions = [
            ("quote_snapshots", "snapshots", "captured_at", 300, "per-symbol quote/depth snapshots"),
            ("funding_history", "funding_rates", "funding_time", 12 * 3600, "funding observations"),
            ("open_interest_history", "open_interest_history", "timestamp", 3 * 3600, "hourly OI observations"),
            ("liquidation_stream", "liquidation_events", "event_time", 15 * 60, "sampled force-order events; event silence is not proof of stream failure"),
            ("intelligence_memory", "intelligence_memory", "observed_at", 2 * 3600, "persisted closed-candle memory observations"),
            ("anomaly_history", "anomaly_events", "last_seen_at", 2 * 3600, "persisted anomaly observations"),
        ]
        for name, table, column, stale_seconds, scope in definitions:
            result = connection.execute(
                f"SELECT COUNT(*), MAX({column}) FROM {table}"
            ).fetchone()
            rows.append(_source_row(name, result[0], result[1], now, stale_seconds, scope))

    pair_coverage = (present_pairs / candle_pairs * 100) if candle_pairs else 0.0
    gap_frame = pd.DataFrame(gaps)
    source_frame = pd.DataFrame(rows)
    summary = {
        "expected_candle_pairs": candle_pairs,
        "present_candle_pairs": present_pairs,
        "candle_pair_coverage_pct": round(pair_coverage, 1),
        "observed_gap_count": int(gap_frame["observed_gaps"].sum()) if not gap_frame.empty else 0,
        "fresh_sources": int((source_frame["status"] == "FRESH").sum()) if not source_frame.empty else 0,
        "stale_sources": int((source_frame["status"] == "STALE").sum()) if not source_frame.empty else 0,
        "future_timestamp_sources": int((source_frame["status"] == "CLOCK_SKEW").sum()) if not source_frame.empty else 0,
        "empty_sources": int((source_frame["status"] == "NO_DATA").sum()) if not source_frame.empty else 0,
        "open_or_future_candles": open_or_future_candles,
        "invalid_candle_timestamps": invalid_candle_timestamps,
    }
    return {"summary": summary, "sources": source_frame, "candle_gaps": gap_frame}
