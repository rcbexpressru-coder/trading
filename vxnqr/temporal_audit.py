"""Stage 33: prefix-invariance audit for look-ahead leakage in candle features."""
from __future__ import annotations

import numpy as np
import pandas as pd

from vxnqr.indicators import add_indicators
from vxnqr.market_structure import add_market_structure


FEATURE_COLUMNS = (
    "ema_20", "ema_50", "ema_200", "rsi_14", "macd", "macd_signal",
    "macd_hist", "bb_mid", "bb_upper", "bb_lower", "atr_14",
    "swing_high", "swing_low", "swing_high_type", "swing_low_type",
    "structure_event", "structure_level",
)


def causal_feature_builder(candles: pd.DataFrame) -> pd.DataFrame:
    """The project's current causal indicator/confirmed-structure pipeline."""
    return add_market_structure(add_indicators(candles))


def _equal(left, right, tolerance):
    if pd.isna(left) and pd.isna(right):
        return True
    if pd.isna(left) or pd.isna(right):
        return False
    if isinstance(left, (int, float, np.number)) and isinstance(right, (int, float, np.number)):
        return bool(np.isclose(float(left), float(right), rtol=tolerance, atol=tolerance))
    return str(left) == str(right)


def audit_prefix_invariance(
    candles: pd.DataFrame,
    feature_builder=causal_feature_builder,
    feature_columns=FEATURE_COLUMNS,
    checkpoints: int = 12,
    min_prefix: int = 220,
    tolerance: float = 1e-10,
) -> dict:
    """Compare each checkpoint's prefix-only feature values to full-history values.

    A causal feature at time t must be unchanged when observations after t are
    appended. This detects many forms of future leakage, but cannot prove every
    downstream strategy or external data join is causal.
    """
    required = {"open", "high", "low", "close"}
    if candles is None or candles.empty or not required.issubset(candles.columns):
        return {"status": "INSUFFICIENT_DATA", "reason": "OHLC candles are missing."}
    data = candles.copy()
    if "open_time" in data:
        data = data.sort_values("open_time")
    data = data.reset_index(drop=True)
    if len(data) < min_prefix + 1:
        return {"status": "INSUFFICIENT_DATA", "reason": f"Need at least {min_prefix + 1} candles."}
    full = feature_builder(data)
    available = [name for name in feature_columns if name in full.columns]
    if not available:
        return {"status": "INSUFFICIENT_DATA", "reason": "No requested feature columns were produced."}
    start = min_prefix - 1
    positions = np.unique(np.linspace(start, len(data) - 2, num=min(checkpoints, len(data) - start - 1), dtype=int))
    mismatches = []
    comparisons = 0
    for pos in positions:
        prefix = feature_builder(data.iloc[:pos + 1].copy())
        for column in available:
            comparisons += 1
            expected = prefix.iloc[-1][column]
            observed = full.iloc[pos][column]
            if not _equal(expected, observed, tolerance):
                mismatches.append({
                    "position": int(pos), "open_time": str(data.iloc[pos].get("open_time", pos)),
                    "feature": column,
                    "prefix_value": None if pd.isna(expected) else str(expected),
                    "full_history_value": None if pd.isna(observed) else str(observed),
                })
    return {
        "status": "PASS" if not mismatches else "LOOKAHEAD_OR_NONCAUSAL_FEATURE_DETECTED",
        "checkpoints": len(positions), "features_checked": available,
        "comparisons": comparisons, "mismatch_count": len(mismatches),
        "mismatches": mismatches[:100],
        "note": "Prefix invariance is a diagnostic, not a proof of strategy-wide causality. It does not audit future leakage in labels, joins, universe selection, or external feeds.",
    }


def audit_candle_integrity(candles: pd.DataFrame) -> dict:
    """Check ordering, duplicate times and OHLC invariants without mutating data."""
    if candles is None or candles.empty:
        return {"status": "INSUFFICIENT_DATA", "issues": ["No candles supplied."]}
    issues = []
    data = candles.copy()
    if "open_time" in data:
        times = pd.to_datetime(data["open_time"], utc=True, errors="coerce")
        if times.isna().any():
            issues.append("Invalid open_time values.")
        valid = times.dropna()
        if not valid.is_monotonic_increasing:
            issues.append("Candle open_time is not monotonic increasing.")
        if valid.duplicated().any():
            issues.append("Duplicate candle open_time values.")
    numeric = data[["open", "high", "low", "close"]].apply(pd.to_numeric, errors="coerce")
    if numeric.isna().any().any():
        issues.append("Missing or non-numeric OHLC values.")
    if (numeric["high"] < numeric[["open", "close", "low"]].max(axis=1)).any():
        issues.append("High is below at least one OHLC component.")
    if (numeric["low"] > numeric[["open", "close", "high"]].min(axis=1)).any():
        issues.append("Low is above at least one OHLC component.")
    if (numeric <= 0).any().any():
        issues.append("Non-positive OHLC price.")
    return {"status": "PASS" if not issues else "DATA_INTEGRITY_ISSUES",
            "rows": len(data), "issues": issues}
