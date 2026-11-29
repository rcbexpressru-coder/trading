"""Prospective, immutable shadow-intelligence ledger and delayed outcome review."""
from __future__ import annotations

import json
import pandas as pd


def build_shadow_record(memory_record: dict, version: str = "stage25-v1") -> dict | None:
    """Freeze a compact, explainable conclusion from one closed-candle memory row."""
    if not memory_record:
        return None
    trend = str(memory_record.get("regime", "RANGE_OR_MIXED"))
    state = {
        "TREND_UP": "BULLISH_CONTEXT",
        "TREND_DOWN": "BEARISH_CONTEXT",
    }.get(trend, "MIXED_CONTEXT")
    payload = {
        "schema_version": version,
        "context": state,
        "trend_state": trend,
        "close": memory_record.get("close"),
        "ema20": memory_record.get("ema20"),
        "ema50": memory_record.get("ema50"),
        "ema200": memory_record.get("ema200"),
        "rsi14": memory_record.get("rsi14"),
        "atr14_pct": memory_record.get("atr14_pct"),
        "return_1h_pct": memory_record.get("return_1h_pct"),
        "return_24h_pct": memory_record.get("return_24h_pct"),
        "relative_volume": memory_record.get("volume_ratio"),
        "observed_events": list(memory_record.get("events", [])),
        "interpretation": "Descriptive trend and condition snapshot; not a directional forecast or trade signal.",
    }
    return {
        "symbol": str(memory_record["symbol"]),
        "timeframe": str(memory_record["timeframe"]),
        "source_close_time": str(memory_record["source_close_time"]),
        "recorded_at": str(memory_record["observed_at"]),
        "close": float(memory_record["close"]),
        "context": state,
        "payload": payload,
    }


def evaluate_shadow_outcomes(observations: pd.DataFrame, candles: pd.DataFrame, horizons=(1, 4, 24)):
    """Attach later closed-candle returns to frozen shadow observations."""
    if observations is None or observations.empty or candles is None or candles.empty:
        return pd.DataFrame()
    if not {"source_close_time", "close", "context"}.issubset(observations.columns):
        return pd.DataFrame()
    if not {"close_time", "close"}.issubset(candles.columns):
        return pd.DataFrame()
    bars = candles.copy()
    bars["close_time"] = pd.to_datetime(bars["close_time"], utc=True, errors="coerce")
    bars["close"] = pd.to_numeric(bars["close"], errors="coerce")
    now = pd.Timestamp.now(tz="UTC")
    bars = bars.dropna(subset=["close_time", "close"])
    bars = bars.loc[(bars["close_time"] <= now) & (bars["close"] > 0)]
    bars = bars.sort_values("close_time").drop_duplicates("close_time", keep="last").reset_index(drop=True)
    if bars.empty:
        return pd.DataFrame()
    times = bars["close_time"]
    rows = []
    for _, observation in observations.iterrows():
        anchor_time = pd.to_datetime(observation["source_close_time"], utc=True, errors="coerce")
        anchor = float(observation["close"])
        if pd.isna(anchor_time) or anchor <= 0:
            continue
        row = {
            "source_close_time": anchor_time, "context": observation["context"],
            "anchor_close": anchor,
        }
        for horizon in horizons:
            target = anchor_time + pd.Timedelta(hours=int(horizon))
            position = int(times.searchsorted(target, side="left"))
            value = None
            if position < len(bars):
                value = round((float(bars.iloc[position]["close"]) / anchor - 1) * 100, 10)
            row[f"forward_{int(horizon)}h_pct"] = value
        rows.append(row)
    return pd.DataFrame(rows)


def decode_shadow_payload(value):
    try:
        parsed = json.loads(value) if isinstance(value, str) else value
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError):
        return {}
