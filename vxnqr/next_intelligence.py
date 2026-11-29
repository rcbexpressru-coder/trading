"""Stages 14–17: transition, fragility, relationship graph and evidence utility.

Every output is descriptive or historical. No model emits a forecast probability.
"""
from __future__ import annotations

import math
import pandas as pd

from vxnqr.regime import classify_market_regime


def _closed(frame: pd.DataFrame) -> pd.DataFrame:
    if frame is None or frame.empty or not {"close_time", "close"}.issubset(frame.columns):
        return pd.DataFrame()
    data = frame.copy()
    data["close_time"] = pd.to_datetime(data["close_time"], utc=True, errors="coerce")
    data["close"] = pd.to_numeric(data["close"], errors="coerce")
    data = data.dropna(subset=["close_time", "close"])
    data = data.loc[(data["close_time"] <= pd.Timestamp.now(tz="UTC")) & (data["close"] > 0)]
    return data.sort_values("close_time").drop_duplicates("close_time", keep="last").reset_index(drop=True)


def regime_transition_history(candles: pd.DataFrame, step: int = 6, max_states: int = 80) -> dict:
    """Reconstruct historical regime states from prior-only candle prefixes."""
    data = _closed(candles)
    if len(data) < 240:
        return {"state": "INSUFFICIENT_DATA", "timeline": pd.DataFrame(), "transitions": pd.DataFrame(),
                "observations": 0, "persistence": None}
    positions = list(range(219, len(data), max(1, int(step))))[-max(1, int(max_states)):]
    timeline = []
    for pos in positions:
        state = classify_market_regime(data.iloc[:pos + 1])["state"]
        timeline.append({"time": data.iloc[pos]["close_time"], "state": state})
    frame = pd.DataFrame(timeline)
    if frame.empty:
        return {"state": "INSUFFICIENT_DATA", "timeline": frame, "transitions": pd.DataFrame(),
                "observations": 0, "persistence": None}
    transitions = []
    for i in range(1, len(frame)):
        prior, current = frame.iloc[i - 1], frame.iloc[i]
        transitions.append({"From": prior["state"], "To": current["state"],
                            "Count": 1, "At (UTC)": current["time"]})
    transition_frame = pd.DataFrame(transitions)
    if not transition_frame.empty:
        transition_frame = (transition_frame.groupby(["From", "To"], as_index=False)
                            .agg(Observations=("Count", "sum")))
        transition_frame["Share of observed transitions %"] = (
            transition_frame["Observations"] / transition_frame["Observations"].sum() * 100
        ).round(1)
        transition_frame = transition_frame.sort_values("Observations", ascending=False)
    states = frame["state"].tolist()
    persistence = sum(a == b for a, b in zip(states, states[1:])) / max(1, len(states) - 1) * 100
    return {"state": "READY", "timeline": frame, "transitions": transition_frame,
            "observations": len(frame), "persistence": round(persistence, 1),
            "current_state": states[-1]}


def _finite(value):
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def assess_market_fragility(symbol: str, liquidity: dict, volatility: dict,
                            anomaly: dict, positioning: dict, book: dict | None = None,
                            liquidation: dict | None = None) -> dict:
    """Non-directional fragility score; unavailable inputs reduce coverage."""
    book, liquidation = book or {}, liquidation or {}
    components, missing = [], []
    def add(name, value, points, evidence):
        if value is None or value in {"INSUFFICIENT_DATA", "UNKNOWN"}:
            missing.append(name)
        else:
            components.append({"domain": name, "points": int(points), "evidence": evidence})
    spread_multiple = _finite(liquidity.get("spread_multiple"))
    depth_multiple = _finite(liquidity.get("depth_multiple"))
    add("spread stress", spread_multiple, 20 if spread_multiple >= 2 else 10 if spread_multiple >= 1.5 else 0,
        f"Spread vs baseline {spread_multiple:.2f}x" if spread_multiple is not None else "")
    add("depth stress", depth_multiple, 20 if depth_multiple <= .5 else 10 if depth_multiple <= .75 else 0,
        f"Depth vs baseline {depth_multiple:.2f}x" if depth_multiple is not None else "")
    vol_state = volatility.get("state")
    add("volatility clustering", vol_state, 20 if vol_state == "EXTREME_CLUSTER" else 12 if vol_state == "EXPANDING" else 0,
        f"Volatility state {vol_state}" if vol_state else "")
    anomaly_level = anomaly.get("level")
    add("anomaly monitor", anomaly_level, 20 if anomaly_level == "HIGH" else 12 if anomaly_level == "ELEVATED" else 5 if anomaly_level == "WATCH" else 0,
        f"Anomaly level {anomaly_level}" if anomaly_level else "")
    funding_state = positioning.get("participation")
    oi_change = _finite(positioning.get("open_interest_change_pct"))
    add("futures positioning", oi_change, 10 if oi_change is not None and abs(oi_change) >= 10 else 0,
        f"24h OI change {oi_change:+.2f}%" if oi_change is not None else "")
    book_imbalance = _finite(book.get("imbalance_pct"))
    add("order book snapshot", book_imbalance, 8 if book_imbalance is not None and abs(book_imbalance) >= 35 else 0,
        f"Top-book imbalance {book_imbalance:+.1f}%" if book_imbalance is not None else "")
    liquidation_state = liquidation.get("state")
    liquidation_count = _finite(liquidation.get("count"))
    add("observed liquidations", liquidation_count, 12 if liquidation_count and liquidation_count >= 10 else 0,
        f"{int(liquidation_count)} observed force-order events; {liquidation_state}" if liquidation_count is not None else "")
    coverage = len(components)
    score = sum(item["points"] for item in components)
    # Scale only over observed domains, but cap and label coverage so missing inputs are visible.
    normalized = round(score / max(1, coverage) * 7, 1) if coverage else None
    level = ("INSUFFICIENT_DATA" if coverage < 3 else
             "HIGH_FRAGILITY" if normalized >= 65 else
             "ELEVATED_FRAGILITY" if normalized >= 35 else "LOWER_OBSERVED_FRAGILITY")
    return {"symbol": symbol, "state": level, "score": normalized, "raw_points": score,
            "coverage": coverage, "coverage_total": 7, "missing": missing,
            "components": components,
            "note": "Heuristic non-directional attention score, not a probability, liquidation forecast or execution-cost estimate."}


def relationship_graph(candles_by_symbol: dict, lookback: int = 72, min_observations: int = 30,
                       high_corr: float = .75) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Create an empirical co-movement edge list and per-asset degree summary."""
    returns = {}
    for symbol, candles in (candles_by_symbol or {}).items():
        data = _closed(candles)
        if len(data) >= min_observations + 1:
            returns[symbol] = data.set_index("close_time")["close"].pct_change(fill_method=None)
    if len(returns) < 2:
        return pd.DataFrame(), pd.DataFrame()
    aligned = pd.concat(returns, axis=1).tail(max(lookback, min_observations))
    edges = []
    for i, left in enumerate(aligned.columns):
        for right in aligned.columns[i + 1:]:
            pair = aligned[[left, right]].dropna()
            if len(pair) < min_observations:
                continue
            corr = _finite(pair[left].corr(pair[right]))
            if corr is None:
                continue
            relation = "STRONG_POSITIVE_LINK" if corr >= high_corr else (
                "STRONG_NEGATIVE_LINK" if corr <= -0.30 else "MODERATE_OR_WEAK_LINK")
            edges.append({"Asset A": left, "Asset B": right, "Correlation": round(corr, 3),
                          "Observations": len(pair), "Relationship": relation})
    edge_frame = pd.DataFrame(edges)
    degree = {}
    if not edge_frame.empty:
        strong = edge_frame[edge_frame["Relationship"] != "MODERATE_OR_WEAK_LINK"]
        for symbol in aligned.columns:
            subset = strong[(strong["Asset A"] == symbol) | (strong["Asset B"] == symbol)]
            degree[symbol] = {"Symbol": symbol, "Strong links": len(subset),
                              "Mean absolute strong correlation": round(float(subset["Correlation"].abs().mean()), 3) if len(subset) else None}
    return edge_frame.sort_values("Correlation", key=lambda s: s.abs(), ascending=False) if not edge_frame.empty else edge_frame, pd.DataFrame(degree.values())


def _wilson(successes: int, total: int) -> tuple[float | None, float | None]:
    if total <= 0:
        return None, None
    z = 1.96
    p = successes / total
    den = 1 + z*z/total
    center = (p + z*z/(2*total)) / den
    margin = z * math.sqrt((p*(1-p)/total) + z*z/(4*total*total)) / den
    return (center-margin)*100, (center+margin)*100


def adaptive_evidence_audit(candles: pd.DataFrame, step: int = 4, horizon: int = 4,
                            max_events: int = 250, min_events: int = 30) -> dict:
    """Audit a fixed EMA trend observation against subsequent returns, grouped by regime.

    Signal and regime are computed strictly from the prefix ending at event time.
    Future bars label outcomes only. This is a research baseline, not a fitted model.
    """
    data = _closed(candles)
    columns = ["event_time", "regime", "observation", "forward_return_pct", "aligned_return_pct", "outcome"]
    if len(data) < 240:
        return {"state": "INSUFFICIENT_DATA", "events": pd.DataFrame(columns=columns),
                "summary": pd.DataFrame(), "observations": 0}
    events = []
    positions = list(range(219, len(data) - int(horizon), max(1, int(step))))[-max_events:]
    for pos in positions:
        prefix = data.iloc[:pos + 1].copy()
        close = prefix["close"]
        ema20, ema50 = close.ewm(span=20, adjust=False).mean().iloc[-1], close.ewm(span=50, adjust=False).mean().iloc[-1]
        direction = 1 if close.iloc[-1] > ema20 > ema50 else -1 if close.iloc[-1] < ema20 < ema50 else 0
        if direction == 0:
            continue
        regime = classify_market_regime(prefix)["state"]
        future_close = float(data.iloc[pos + int(horizon)]["close"])
        event_close = float(data.iloc[pos]["close"])
        forward = (future_close / event_close - 1) * 100
        aligned = forward * direction
        events.append({"event_time": data.iloc[pos]["close_time"], "regime": regime,
                       "observation": "EMA20_ABOVE_EMA50" if direction > 0 else "EMA20_BELOW_EMA50",
                       "forward_return_pct": forward, "aligned_return_pct": aligned,
                       "outcome": "ALIGNED" if aligned > 0 else "NOT_ALIGNED"})
    frame = pd.DataFrame(events, columns=columns)
    summaries = []
    if not frame.empty:
        for (regime, observation), group in frame.groupby(["regime", "observation"]):
            n = len(group)
            wins = int((group["aligned_return_pct"] > 0).sum())
            low, high = _wilson(wins, n)
            summaries.append({"Regime": regime, "Observation": observation, "Events": n,
                              "Aligned outcomes": wins, "Alignment share %": round(wins/n*100, 1),
                              "Wilson 95% low %": round(low, 1), "Wilson 95% high %": round(high, 1),
                              "Median aligned return %": round(float(group["aligned_return_pct"].median()), 4),
                              "Sample label": "LOW_SAMPLE" if n < min_events else "DESCRIPTIVE_SAMPLE"})
    return {"state": "READY" if len(frame) else "NO_DIRECTIONAL_OBSERVATIONS",
            "events": frame, "summary": pd.DataFrame(summaries), "observations": len(frame),
            "method": "Fixed EMA20/EMA50 alignment; prefix-only signal/regime; future bars label outcomes only."}
