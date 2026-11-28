"""Explainable regime classification and regime-conditioned historical research."""
from __future__ import annotations

import pandas as pd

from vxnqr.advanced_intelligence import analyze_volatility_clustering
from vxnqr.market_intelligence import detect_market_regime


def classify_market_regime(
    candles: pd.DataFrame,
    anomaly_level: str | None = None,
    market_stress_state: str | None = None,
) -> dict:
    """Classify trend, range, volatility and stress context from closed 1h bars."""
    base = detect_market_regime(candles, period=14)
    volatility = analyze_volatility_clustering(candles)
    if base["regime"] == "INSUFFICIENT_DATA" or volatility["state"] == "INSUFFICIENT_DATA":
        return {
            "state": "INSUFFICIENT_DATA", "trend_state": "UNKNOWN",
            "volatility_state": volatility["state"], "adx": base.get("adx"),
            "volatility_ratio": volatility.get("volatility_ratio"),
            "historical_volatility_percentile": volatility.get("historical_percentile"),
            "stress_context": "UNKNOWN", "evidence": ["Insufficient closed-candle history"],
        }

    stress = market_stress_state in {"BROAD_MARKET_STRESS", "ELEVATED_MARKET_STRESS"}
    severe_anomaly = anomaly_level == "HIGH"
    expanding = volatility["state"] in {"EXPANDING", "EXTREME_CLUSTER"}
    base_high_vol = str(base["regime"]).startswith("HIGH_VOLATILITY")
    if (stress and (expanding or severe_anomaly)) or (severe_anomaly and expanding):
        state = "STRESSED"
    elif expanding or base_high_vol:
        state = "HIGH_VOLATILITY"
    elif base["regime"] == "TRENDING_UP":
        state = "TRENDING_UP"
    elif base["regime"] == "TRENDING_DOWN":
        state = "TRENDING_DOWN"
    elif base["regime"] in {"RANGING", "HIGH_VOLATILITY_RANGE"}:
        state = "RANGE_BOUND"
    else:
        state = "TRANSITION"

    evidence = [
        f"ADX {base['adx']:.2f}" if base.get("adx") is not None else "ADX unavailable",
        f"Trend direction {base.get('direction', 'UNKNOWN')}",
        f"Volatility clustering {volatility['state']}",
    ]
    if anomaly_level:
        evidence.append(f"Anomaly level {anomaly_level}")
    if market_stress_state:
        evidence.append(f"Market stress {market_stress_state}")
    return {
        "state": state,
        "trend_state": base.get("regime", "UNKNOWN"),
        "volatility_state": volatility["state"],
        "adx": base.get("adx"),
        "volatility_ratio": volatility.get("volatility_ratio"),
        "historical_volatility_percentile": volatility.get("historical_percentile"),
        "stress_context": market_stress_state or ("HIGH_ANOMALY" if severe_anomaly else "NOT_FLAGGED"),
        "evidence": evidence,
    }


def evaluate_regime_conditioned_history(
    candles_1h: pd.DataFrame,
    horizons=(1, 4, 24),
    step: int = 4,
    max_events: int = 100,
    min_history: int = 215,
) -> dict:
    """Measure subsequent returns by regime, using only pre-event candle history."""
    if step < 1 or max_events < 1 or min_history < 215:
        raise ValueError("step/max_events must be positive and min_history >= 215")
    hs = tuple(int(h) for h in horizons)
    if not hs or any(h <= 0 for h in hs):
        raise ValueError("horizons must contain positive whole hours")
    if candles_1h is None or candles_1h.empty or not {"close_time", "close"}.issubset(candles_1h):
        data = pd.DataFrame()
    else:
        data = candles_1h.copy()
        data["close_time"] = pd.to_datetime(data["close_time"], utc=True, errors="coerce")
        data["close"] = pd.to_numeric(data["close"], errors="coerce")
        data = data.dropna(subset=["close_time", "close"])
        data = data.loc[(data["close_time"] <= pd.Timestamp.now(tz="UTC")) & (data["close"] > 0)]
        data = data.sort_values("close_time").drop_duplicates("close_time", keep="last").reset_index(drop=True)

    columns = ["event_time", "regime", "trend_state", "volatility_state", "adx"]
    for h in hs:
        columns.extend([f"forward_{h}h_pct"])
    empty = pd.DataFrame(columns=columns)
    if len(data) < min_history:
        return {"details": empty, "summary": pd.DataFrame(), "insufficient_history": True,
                "observations": 0}

    positions = list(range(min_history - 1, len(data), step))[-max_events:]
    rows = []
    for pos in positions:
        event = data.iloc[pos]
        prefix = data.iloc[:pos + 1]
        regime = classify_market_regime(prefix)
        row = {
            "event_time": event["close_time"], "regime": regime["state"],
            "trend_state": regime["trend_state"], "volatility_state": regime["volatility_state"],
            "adx": regime["adx"],
        }
        for h in hs:
            target = event["close_time"] + pd.Timedelta(hours=h)
            future_pos = int(data["close_time"].searchsorted(target, side="left"))
            value = None
            if future_pos < len(data):
                future = float(data.iloc[future_pos]["close"])
                value = (future / float(event["close"]) - 1) * 100 if future > 0 else None
            row[f"forward_{h}h_pct"] = value
        rows.append(row)

    details = pd.DataFrame(rows, columns=columns)
    summaries = []
    for state, group in details.groupby("regime", sort=True):
        for h in hs:
            values = pd.to_numeric(group[f"forward_{h}h_pct"], errors="coerce").dropna()
            summaries.append({
                "Regime": state, "Horizon": f"{h}h",
                "Observations": len(group), "Available outcomes": len(values),
                "Missing outcomes": len(group) - len(values),
                "Median return %": round(float(values.median()), 4) if len(values) else None,
                "Mean absolute move %": round(float(values.abs().mean()), 4) if len(values) else None,
                "Positive share %": round(float((values > 0).mean() * 100), 1) if len(values) else None,
            })
    return {"details": details, "summary": pd.DataFrame(summaries),
            "insufficient_history": False, "observations": len(details)}
