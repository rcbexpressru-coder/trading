"""Explainable descriptive market anomaly scoring."""
from __future__ import annotations


def assess_market_anomaly(
    volume: dict,
    volatility: dict,
    liquidity: dict,
    positioning: dict | None = None,
) -> dict:
    """Combine independent observations into a heuristic attention score, never a forecast."""
    components = []
    available = 0
    score = 0

    volume_state = (volume or {}).get("state")
    if volume_state and volume_state != "INSUFFICIENT_DATA":
        available += 1
        multiple = (volume or {}).get("multiple")
        if volume_state == "SPIKE":
            points = 35
            evidence = f"Volume spike ({multiple:.2f}x its 20-bar median)" if multiple is not None else "Volume spike"
        elif volume_state == "ELEVATED":
            points = 20
            evidence = f"Elevated volume ({multiple:.2f}x its 20-bar median)" if multiple is not None else "Elevated volume"
        else:
            points, evidence = 0, ""
        if points:
            score += points
            components.append({"name": "volume", "points": points, "evidence": evidence})

    volatility_state = (volatility or {}).get("state")
    if volatility_state and volatility_state != "INSUFFICIENT_DATA":
        available += 1
        if volatility_state == "HIGH":
            points = 30
            percentile = (volatility or {}).get("percentile")
            evidence = f"High volatility (historical percentile {percentile:.1f})" if percentile is not None else "High volatility"
            score += points
            components.append({"name": "volatility", "points": points, "evidence": evidence})

    liquidity_state = (liquidity or {}).get("state")
    if liquidity_state and liquidity_state != "INSUFFICIENT_DATA":
        available += 1
        if liquidity_state == "WIDE":
            points = 25
            spread = (liquidity or {}).get("spread_bps")
            evidence = f"Wide quoted spread ({spread:.2f} bps)" if spread is not None else "Wide quoted spread"
        elif liquidity_state == "MODERATE":
            points, evidence = 12, "Moderately wide quoted spread"
        elif liquidity_state == "INVALID_BOOK":
            points, evidence = 25, "Invalid top-of-book snapshot"
        else:
            points, evidence = 0, ""
        if points:
            score += points
            components.append({"name": "liquidity", "points": points, "evidence": evidence})

    oi_change = (positioning or {}).get("open_interest_change_pct")
    if oi_change is not None:
        if abs(float(oi_change)) >= 5:
            score += 10
            components.append({
                "name": "open_interest",
                "points": 10,
                "evidence": f"Large 24h open-interest change ({float(oi_change):+.2f}%)",
            })

    if available < 2:
        level = "INSUFFICIENT_DATA"
    elif score >= 60:
        level = "HIGH"
    elif score >= 35:
        level = "ELEVATED"
    elif score >= 15:
        level = "WATCH"
    else:
        level = "NORMAL"

    explanation = "; ".join(item["evidence"] for item in components)
    if not explanation:
        explanation = (
            "No unusual conditions detected in the available inputs."
            if level == "NORMAL" else "At least two independent inputs are required."
        )
    return {
        "level": level,
        "score": min(score, 100),
        "coverage": available,
        "components": components,
        "explanation": explanation,
    }
