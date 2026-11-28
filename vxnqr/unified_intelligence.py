"""Unified, explainable cross-domain market intelligence matrix.

Directional evidence is kept separate from contextual/risk evidence. Scores are
weighted evidence balances, never probabilities, forecasts, or trade signals.
"""
from __future__ import annotations

import math

import pandas as pd
from typing import Any


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def build_market_intelligence_matrix(inputs: dict[str, dict], generated_at: str | None = None) -> dict:
    """Build one deterministic assessment per symbol from existing VXNQR outputs.

    Expected domains: regime, confluence, anomaly, liquidity, positioning,
    funding, volume, volatility, relative_strength. Missing domains reduce
    coverage and are never silently imputed.
    """
    rows = []
    for symbol in sorted(inputs):
        item = inputs[symbol] or {}
        regime = item.get("regime") or {}
        confluence = item.get("confluence") or {}
        anomaly = item.get("anomaly") or {}
        liquidity = item.get("liquidity") or {}
        positioning = item.get("positioning") or {}
        funding = item.get("funding") or {}
        volume = item.get("volume") or {}
        volatility = item.get("volatility") or {}
        relative = item.get("relative_strength") or {}

        domains = {
            "regime": regime.get("state") not in (None, "INSUFFICIENT_DATA"),
            "confluence": confluence.get("state") not in (None, "INSUFFICIENT_DATA"),
            "anomaly": anomaly.get("level") not in (None, "INSUFFICIENT_DATA") and _number(anomaly.get("coverage")) is not None,
            "liquidity": liquidity.get("state") not in (None, "INSUFFICIENT_DATA"),
            "futures": positioning.get("participation") not in (None, "INSUFFICIENT_DATA") or positioning.get("funding_bias") not in (None, "UNAVAILABLE"),
            "funding": funding.get("state") not in (None, "INSUFFICIENT_DATA", "UNAVAILABLE"),
            "volume": volume.get("state") not in (None, "INSUFFICIENT_DATA"),
            "relative_strength": _number(relative.get("change_pct")) is not None,
            "volatility": volatility.get("state") not in (None, "INSUFFICIENT_DATA", "UNAVAILABLE"),
        }
        available = sum(domains.values())
        evidence, conflicts, risk_flags = [], [], []

        directional_votes = []
        balance = _number(confluence.get("directional_balance"))
        if domains["confluence"] and balance is not None:
            directional_votes.append(("multi-timeframe confluence", max(-100.0, min(100.0, balance)), 2.0))
            evidence.append(f"Confluence {confluence.get('state')} ({balance:+.1f} weighted balance)")
        trend = str(regime.get("trend_state", "UNKNOWN"))
        if domains["regime"] and trend in {"TRENDING_UP", "TRENDING_DOWN"}:
            direction = 1.0 if trend == "TRENDING_UP" else -1.0
            directional_votes.append(("regime trend", direction * 100.0, 1.0))
            evidence.append(f"Regime trend {trend}")
        elif domains["regime"]:
            evidence.append(f"Regime {regime.get('state')} ({trend})")

        total_weight = sum(weight for _, _, weight in directional_votes)
        directional_balance = (
            sum(value * weight for _, value, weight in directional_votes) / total_weight
            if total_weight else None
        )
        if directional_balance is None:
            direction_state = "UNRESOLVED"
        elif directional_balance >= 20:
            direction_state = "BULLISH_LEAN"
        elif directional_balance <= -20:
            direction_state = "BEARISH_LEAN"
        else:
            direction_state = "MIXED_OR_NEUTRAL"
        if len(directional_votes) > 1 and any(v[1] > 0 for v in directional_votes) and any(v[1] < 0 for v in directional_votes):
            conflicts.append("Directional regime and confluence evidence disagree")

        anomaly_level = str(anomaly.get("level", "UNAVAILABLE"))
        if anomaly_level in {"HIGH", "ELEVATED", "WATCH"}:
            risk_flags.append(f"{anomaly_level} anomaly attention")
        if domains["anomaly"]:
            evidence.append(f"Anomaly {anomaly_level}, coverage {anomaly.get('coverage')}/{anomaly.get('coverage_total', 4)}")
        liquidity_state = str(liquidity.get("state", "UNAVAILABLE"))
        if liquidity_state in {"WIDE", "DETERIORATING", "INVALID_BOOK"}:
            risk_flags.append(f"Liquidity condition {liquidity_state}")
        if domains["liquidity"]:
            evidence.append(f"Quoted liquidity {liquidity_state}")
        funding_state = str(funding.get("state", "UNAVAILABLE"))
        if funding_state in {"SPIKE", "ELEVATED"}:
            risk_flags.append(f"Funding dislocation {funding_state}")
        participation = str(positioning.get("participation", "UNAVAILABLE"))
        if domains["futures"]:
            evidence.append(f"Futures positioning {participation}; funding bias {positioning.get('funding_bias', 'UNAVAILABLE')}")
        if participation in {"PRICE_UP_OI_UP", "PRICE_DOWN_OI_UP"}:
            risk_flags.append("Open interest expanding alongside price movement")
        if domains["funding"]:
            evidence.append(f"Funding deviation {funding_state}")
        volume_state = str(volume.get("state", "UNAVAILABLE"))
        if volume_state in {"SPIKE", "ELEVATED"}:
            risk_flags.append(f"Unusual volume {volume_state}")
        if domains["volume"]:
            evidence.append(f"Adaptive volume activity {volume_state}")
        vol_state = str(volatility.get("state", "UNAVAILABLE"))
        if vol_state in {"HIGH", "EXPANDING", "EXTREME_CLUSTER"}:
            risk_flags.append(f"Volatility pressure {vol_state}")
        if domains["volatility"]:
            evidence.append(f"Volatility context {vol_state}")
        if domains["relative_strength"]:
            evidence.append(f"24h relative move {relative.get('change_pct')}% (universe rank {relative.get('rank', '—')})")

        if available < 3:
            assessment = "LOW_EVIDENCE"
        elif conflicts:
            assessment = "DIRECTIONAL_CONFLICT"
        elif len(risk_flags) >= 3:
            assessment = "ELEVATED_CONTEXT_RISK"
        elif direction_state in {"BULLISH_LEAN", "BEARISH_LEAN"}:
            assessment = "DIRECTIONAL_LEAN"
        elif risk_flags:
            assessment = "CAUTIONARY_CONTEXT"
        else:
            assessment = "BALANCED_OR_MIXED"

        rows.append({
            "symbol": symbol,
            "assessment": assessment,
            "direction": direction_state,
            "directional_balance": round(directional_balance, 1) if directional_balance is not None else None,
            "coverage": available,
            "coverage_total": len(domains),
            "coverage_pct": round(available / len(domains) * 100, 1),
            "regime": regime.get("state", "UNAVAILABLE"),
            "confluence": confluence.get("state", "UNAVAILABLE"),
            "anomaly": anomaly_level,
            "liquidity": liquidity_state,
            "futures": participation,
            "funding": funding_state,
            "volume": volume_state,
            "volatility": vol_state,
            "risk_flags": risk_flags,
            "conflicts": conflicts,
            "evidence": evidence,
            "missing_domains": [name for name, present in domains.items() if not present],
            "generated_at": generated_at,
        })
    frame = pd.DataFrame(rows)
    return {"rows": rows, "frame": frame, "symbols": len(rows),
            "low_evidence": sum(row["assessment"] == "LOW_EVIDENCE" for row in rows)}
