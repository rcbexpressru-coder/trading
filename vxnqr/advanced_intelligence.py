"""Advanced cross-asset and volatility-regime intelligence.

All calculations use closed candles and historical baselines that exclude the
current observation wherever a percentile or robust deviation is computed.
These outputs describe market structure; they are not forecasts.
"""
from __future__ import annotations

import math
import pandas as pd


def _closed_returns(candles: pd.DataFrame) -> pd.Series:
    if candles is None or candles.empty or "close" not in candles:
        return pd.Series(dtype=float)
    data = candles.copy()
    if "close_time" in data:
        close_time = pd.to_datetime(data["close_time"], utc=True, errors="coerce")
        data = data.loc[close_time.notna() & (close_time <= pd.Timestamp.now(tz="UTC"))].copy()
    if "open_time" in data:
        data["_time"] = pd.to_datetime(data["open_time"], utc=True, errors="coerce")
        data = data.dropna(subset=["_time"]).sort_values("_time").drop_duplicates("_time", keep="last").set_index("_time")
    close = pd.to_numeric(data["close"], errors="coerce")
    return close.pct_change(fill_method=None).replace([float("inf"), -float("inf")], pd.NA).dropna()


def analyze_volatility_clustering(
    candles: pd.DataFrame,
    short_window: int = 12,
    baseline_window: int = 72,
    history_window: int = 120,
    ewma_decay: float = 0.94,
) -> dict:
    """Describe volatility expansion/compression, EWMA variance and abs-return persistence."""
    empty = {
        "state": "INSUFFICIENT_DATA", "short_volatility_pct": None,
        "baseline_volatility_pct": None, "volatility_ratio": None,
        "historical_percentile": None, "ewma_volatility_pct": None,
        "absolute_return_autocorrelation": None, "observations": 0,
    }
    if short_window < 3 or baseline_window < short_window * 2 or history_window < 20:
        raise ValueError("Invalid volatility windows")
    if not 0 < ewma_decay < 1:
        raise ValueError("ewma_decay must be between 0 and 1")
    returns = _closed_returns(candles)
    if len(returns) < baseline_window + history_window + short_window:
        return {**empty, "observations": int(len(returns))}
    short_vol = returns.rolling(short_window, min_periods=short_window).std(ddof=0)
    current = short_vol.iloc[-1]
    prior = short_vol.iloc[-history_window-short_window:-short_window].dropna()
    long_vol = returns.iloc[-baseline_window:].std(ddof=0)
    if pd.isna(current) or pd.isna(long_vol) or long_vol <= 0 or len(prior) < 20:
        return {**empty, "observations": int(len(prior))}
    ratio = float(current / long_vol)
    percentile = float((prior <= current).mean() * 100)
    squared = returns.iloc[-baseline_window:].pow(2).to_numpy()
    variance = float(squared[0])
    for value in squared[1:]:
        variance = ewma_decay * variance + (1 - ewma_decay) * float(value)
    ewma_vol = math.sqrt(max(variance, 0.0))
    abs_returns = returns.iloc[-baseline_window:].abs()
    autocorr = abs_returns.autocorr(lag=1) if len(abs_returns) > 3 else float("nan")
    if percentile >= 95 and ratio >= 1.5:
        state = "EXTREME_CLUSTER"
    elif percentile >= 80 or ratio >= 1.25:
        state = "EXPANDING"
    elif percentile <= 20 and ratio <= 0.8:
        state = "COMPRESSING"
    else:
        state = "STABLE"
    return {
        "state": state,
        "short_volatility_pct": round(float(current) * 100, 4),
        "baseline_volatility_pct": round(float(long_vol) * 100, 4),
        "volatility_ratio": round(ratio, 3),
        "historical_percentile": round(percentile, 1),
        "ewma_volatility_pct": round(ewma_vol * 100, 4),
        "absolute_return_autocorrelation": round(float(autocorr), 3) if pd.notna(autocorr) else None,
        "observations": int(len(prior)),
    }


def analyze_cross_asset_relationships(
    candle_map: dict[str, pd.DataFrame],
    benchmark: str = "BTCUSDT",
    lookback: int = 24,
    baseline_window: int = 120,
    min_observations: int = 30,
) -> pd.DataFrame:
    """Rank relative divergence and correlation shifts against a benchmark."""
    if lookback < 5 or baseline_window < min_observations or min_observations < 10:
        raise ValueError("Invalid cross-asset windows")
    if benchmark not in candle_map:
        return pd.DataFrame()
    returns = {}
    for symbol, candles in candle_map.items():
        series = _closed_returns(candles)
        if not series.empty and isinstance(series.index, pd.DatetimeIndex):
            returns[symbol] = series
    if benchmark not in returns:
        return pd.DataFrame()
    aligned = pd.concat(returns, axis=1, join="inner").dropna().tail(baseline_window + lookback)
    if benchmark not in aligned or len(aligned) < min_observations + lookback:
        return pd.DataFrame()
    rows = []
    bench = aligned[benchmark]
    for symbol in aligned.columns:
        if symbol == benchmark:
            continue
        pair = aligned[[symbol, benchmark]].dropna()
        recent = pair.tail(lookback)
        prior = pair.iloc[-(baseline_window + lookback):-lookback]
        if len(recent) < lookback or len(prior) < min_observations:
            continue
        current_corr = float(recent[symbol].corr(recent[benchmark]))
        prior_corr = float(prior[symbol].corr(prior[benchmark]))
        # Rolling benchmark-relative cumulative returns create a historical,
        # same-horizon reference distribution; the current window is excluded.
        relative_log = (pair[symbol].clip(lower=-0.999999).add(1).apply(math.log)
                        - pair[benchmark].clip(lower=-0.999999).add(1).apply(math.log))
        rolling_relative = relative_log.rolling(lookback, min_periods=lookback).sum()
        baseline = rolling_relative.iloc[-(baseline_window + lookback):-lookback].dropna()
        current_relative = float(rolling_relative.iloc[-1])
        if len(baseline) < min_observations:
            continue
        median = float(baseline.median())
        mad = float((baseline - median).abs().median())
        scale = 1.4826 * mad
        robust_z = ((current_relative - median) / scale) if scale > 0 else (
            math.copysign(float("inf"), current_relative - median) if current_relative != median else 0.0
        )
        relative_pct = (math.exp(current_relative) - 1) * 100
        corr_delta = current_corr - prior_corr
        if abs(robust_z) >= 2.5:
            state = "DIVERGING"
        elif abs(prior_corr) >= 0.6 and abs(current_corr) < 0.2 and corr_delta <= -0.4:
            state = "CORRELATION_BREAK"
        elif abs(current_corr) >= 0.7:
            state = "STRONGLY_ALIGNED"
        else:
            state = "NORMAL"
        rows.append({
            "Symbol": symbol,
            "Benchmark": benchmark,
            "Relative move %": round(relative_pct, 3),
            "Relative robust z": round(robust_z, 2) if math.isfinite(robust_z) else None,
            "Recent correlation": round(current_corr, 3) if pd.notna(current_corr) else None,
            "Prior correlation": round(prior_corr, 3) if pd.notna(prior_corr) else None,
            "Correlation change": round(corr_delta, 3) if pd.notna(corr_delta) else None,
            "Relationship state": state,
            "Paired returns": int(len(pair)),
        })
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).sort_values(
        ["Relationship state", "Relative robust z"],
        ascending=[True, False], na_position="last"
    ).reset_index(drop=True)


def summarize_market_stress(anomaly_map: dict[str, dict], volatility_map: dict[str, dict]) -> dict:
    """Summarize breadth of simultaneous anomaly and volatility stress."""
    symbols = sorted(set(anomaly_map) | set(volatility_map))
    if not symbols:
        return {
            "symbols": 0, "eligible": 0, "anomalous": 0,
            "high_severity": 0, "volatility_expanding": 0,
            "stress_pct": None, "state": "INSUFFICIENT_DATA",
            "affected_symbols": [],
        }
    eligible = []
    anomalous = []
    high = []
    expanding = []
    for symbol in symbols:
        anomaly = anomaly_map.get(symbol, {})
        volatility = volatility_map.get(symbol, {})
        if anomaly.get("level") not in (None, "INSUFFICIENT_DATA"):
            eligible.append(symbol)
        if anomaly.get("level") in {"WATCH", "ELEVATED", "HIGH"}:
            anomalous.append(symbol)
        if anomaly.get("level") in {"ELEVATED", "HIGH"}:
            high.append(symbol)
        if volatility.get("state") in {"EXPANDING", "EXTREME_CLUSTER"}:
            expanding.append(symbol)
    pct = len(anomalous) / len(eligible) * 100 if eligible else None
    state = ("INSUFFICIENT_DATA" if not eligible else
             "BROAD_MARKET_STRESS" if pct >= 40 and len(expanding) >= 2 else
             "ELEVATED_MARKET_STRESS" if (pct >= 20 and len(anomalous) >= 3) or len(expanding) >= 3 else
             "LOCALIZED_STRESS" if anomalous or expanding else "CALM")
    affected = sorted(set(anomalous) | set(expanding))
    return {
        "symbols": len(symbols), "eligible": len(eligible),
        "anomalous": len(anomalous), "high_severity": len(high),
        "volatility_expanding": len(expanding),
        "stress_pct": round(pct, 1) if pct is not None else None,
        "state": state, "affected_symbols": affected,
    }
