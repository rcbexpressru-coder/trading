"""Adaptive, asset-specific market diagnostics.

Baselines are calculated from prior fully closed candles only. These functions
describe unusual observations; they do not forecast returns or generate trades.
"""
from __future__ import annotations

import math

import pandas as pd


def analyze_adaptive_volume(
    candles: pd.DataFrame,
    reference_window: int = 20,
    history_window: int = 120,
    min_observations: int = 30,
    elevated_quantile: float = 0.80,
    spike_quantile: float = 0.95,
) -> dict:
    """Compare the latest volume/rolling-median ratio with its own past distribution.

    The current ratio is excluded from the historical quantiles and robust
    median/MAD baseline. Only closed candles are eligible.
    """
    empty = {
        "state": "INSUFFICIENT_DATA",
        "current_multiple": None,
        "elevated_threshold": None,
        "spike_threshold": None,
        "robust_z": None,
        "baseline_median": None,
        "baseline_mad": None,
        "observations": 0,
    }
    if reference_window < 2 or history_window < min_observations or min_observations < 10:
        raise ValueError("Invalid adaptive volume windows")
    if not 0 < elevated_quantile < spike_quantile < 1:
        raise ValueError("Quantiles must satisfy 0 < elevated < spike < 1")
    if candles is None or candles.empty or "volume" not in candles:
        return empty

    data = candles.copy()
    if "close_time" in data:
        close_time = pd.to_datetime(data["close_time"], utc=True, errors="coerce")
        data = data.loc[close_time.notna() & (close_time <= pd.Timestamp.now(tz="UTC"))].copy()
    if "open_time" in data:
        data["_time"] = pd.to_datetime(data["open_time"], utc=True, errors="coerce")
        data = data.dropna(subset=["_time"]).sort_values("_time").drop_duplicates("_time", keep="last")
    volume = pd.to_numeric(data["volume"], errors="coerce")
    volume = volume.where(volume >= 0)
    rolling_reference = volume.shift(1).rolling(reference_window, min_periods=reference_window).median()
    multiples = (volume / rolling_reference.where(rolling_reference > 0)).replace(
        [float("inf"), -float("inf")], float("nan")
    ).dropna()
    if len(multiples) < min_observations + 1:
        return {**empty, "observations": int(max(0, len(multiples) - 1))}

    current = float(multiples.iloc[-1])
    baseline = multiples.iloc[:-1].tail(history_window)
    if len(baseline) < min_observations:
        return {**empty, "observations": int(len(baseline))}
    median = float(baseline.median())
    mad = float((baseline - median).abs().median())
    robust_scale = 1.4826 * mad
    robust_z = (current - median) / robust_scale if robust_scale > 0 else (
        math.inf if current > median else 0.0
    )
    elevated = float(baseline.quantile(elevated_quantile))
    spike = float(baseline.quantile(spike_quantile))
    tolerance = max(abs(spike), 1.0) * 1e-12
    if current > spike + tolerance:
        state = "SPIKE"
    elif current > elevated + tolerance:
        state = "ELEVATED"
    else:
        state = "NORMAL"
    return {
        "state": state,
        "current_multiple": round(current, 3),
        "elevated_threshold": round(elevated, 3),
        "spike_threshold": round(spike, 3),
        "robust_z": round(robust_z, 3) if math.isfinite(robust_z) else None,
        "baseline_median": round(median, 3),
        "baseline_mad": round(mad, 3),
        "observations": int(len(baseline)),
    }
