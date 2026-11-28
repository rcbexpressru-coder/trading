"""Explainable descriptive market anomaly scoring."""
from __future__ import annotations


def assess_market_anomaly(volume, volatility, liquidity, positioning=None, funding=None):
    """Combine independent observations into a heuristic attention score, never a forecast."""
    components = []
    available = 0
    score = 0
    volume_state = (volume or {}).get("state")
    if volume_state and volume_state != "INSUFFICIENT_DATA":
        available += 1
        multiple = (volume or {}).get("multiple")
        points = 30 if volume_state == "SPIKE" else 18 if volume_state == "ELEVATED" else 0
        evidence = f"{volume_state.title()} volume ({multiple:.2f}x its 20-bar median)" if points and multiple is not None else (f"{volume_state.title()} volume" if points else "")
        if points:
            score += points
            components.append({"name": "volume", "points": points, "evidence": evidence})
    volatility_state = (volatility or {}).get("state")
    if volatility_state and volatility_state != "INSUFFICIENT_DATA":
        available += 1
        if volatility_state == "HIGH":
            score += 25
            percentile = (volatility or {}).get("percentile")
            evidence = f"High volatility (historical percentile {percentile:.1f})" if percentile is not None else "High volatility"
            components.append({"name": "volatility", "points": 25, "evidence": evidence})
    liquidity_state = (liquidity or {}).get("state")
    if liquidity_state and liquidity_state != "INSUFFICIENT_DATA":
        available += 1
        points = 20 if liquidity_state in {"WIDE", "INVALID_BOOK"} else 10 if liquidity_state == "MODERATE" else 0
        if points:
            spread = (liquidity or {}).get("spread_bps")
            evidence = f"Wide quoted spread ({spread:.2f} bps)" if liquidity_state == "WIDE" and spread is not None else liquidity_state.replace("_", " ").title() + " liquidity/book condition"
            score += points
            components.append({"name": "liquidity", "points": points, "evidence": evidence})
    funding_state = (funding or {}).get("state")
    if funding_state and funding_state != "INSUFFICIENT_DATA":
        available += 1
        points = 20 if funding_state == "SPIKE" else 12 if funding_state == "ELEVATED" else 0
        if points:
            delta, current = (funding or {}).get("change_bps"), (funding or {}).get("current_rate")
            evidence = f"Unusual funding-rate change ({delta:+.2f} bps; current {current:.5%})" if delta is not None and current is not None else "Unusual funding-rate change"
            score += points
            components.append({"name": "funding", "points": points, "evidence": evidence})
    oi_change = (positioning or {}).get("open_interest_change_pct")
    if oi_change is not None:
        oi_change = float(oi_change)
        points = 15 if abs(oi_change) >= 8 else 8 if abs(oi_change) >= 5 else 0
        if points:
            score += points
            components.append({"name": "open_interest", "points": points, "evidence": f"Large 24h open-interest change ({oi_change:+.2f}%)"})
    level = "INSUFFICIENT_DATA" if available < 2 else "HIGH" if score >= 60 else "ELEVATED" if score >= 35 else "WATCH" if score >= 15 else "NORMAL"
    explanation = "; ".join(item["evidence"] for item in components)
    if not explanation:
        explanation = "No unusual conditions detected in the available inputs." if level == "NORMAL" else "At least two independent inputs are required."
    return {"level": level, "score": min(score, 100), "coverage": available, "coverage_total": 4, "components": components, "explanation": explanation}
