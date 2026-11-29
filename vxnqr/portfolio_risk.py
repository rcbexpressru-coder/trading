"""Stage 28: portfolio-level exposure and historical risk diagnostics."""
from __future__ import annotations
import numpy as np
import pandas as pd


def portfolio_risk(returns: pd.DataFrame, weights: dict, confidence: float = 0.95) -> dict:
    """Compute weighted historical portfolio diagnostics from aligned returns (%).

    Weights are research exposures, not orders. No leverage, liquidation, funding,
    execution or margin model is implied. Missing returns are not imputed.
    """
    if returns is None or returns.empty or not weights:
        return {"status":"INSUFFICIENT_DATA","reason":"No aligned return history or weights."}
    names = [name for name in weights if name in returns.columns]
    if not names:
        return {"status":"INSUFFICIENT_DATA","reason":"No weighted assets overlap the return matrix."}
    frame = returns[names].apply(pd.to_numeric,errors="coerce").replace([np.inf,-np.inf],np.nan).dropna()
    if len(frame) < 30:
        return {"status":"INSUFFICIENT_DATA","reason":f"Only {len(frame)} complete aligned observations; 30 required."}
    w = pd.Series({name:float(weights[name]) for name in names})
    gross = float(w.abs().sum())
    if gross <= 0:
        return {"status":"INSUFFICIENT_DATA","reason":"All portfolio weights are zero."}
    w = w / gross
    series = frame.dot(w)
    wealth = (1 + series / 100).cumprod()
    drawdown = wealth / wealth.cummax() - 1
    losses = series.to_numpy()
    cutoff = float(np.quantile(losses,1-confidence))
    tail = losses[losses <= cutoff]
    corr = frame.corr()
    contributions = {}
    for name in names:
        contributions[name] = float((frame[name] * w[name]).mean())
    return {
        "status":"COMPLETED","observations":len(frame),
        "weights_normalized":w.to_dict(),"gross_exposure_weight_units":gross,
        "historical_mean_period_return_pct":float(series.mean()),
        "historical_volatility_period_pct":float(series.std(ddof=1)),
        "historical_var_pct":-cutoff,
        "historical_expected_shortfall_pct":-float(tail.mean()) if len(tail) else None,
        "max_drawdown_pct":float(drawdown.min()*100),
        "correlation":corr,"contributions":contributions,
        "note":"Historical aligned-return diagnostics only. Not a forecast, capital allocation, leverage, margin, liquidation or execution model.",
    }
