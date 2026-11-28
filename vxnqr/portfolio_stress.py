"""Stage 32: portfolio concentration, component risk and transparent stress tests."""
from __future__ import annotations

import numpy as np
import pandas as pd


def portfolio_stress(returns: pd.DataFrame, weights: dict, scenarios: dict | None = None) -> dict:
    """Calculate historical risk decomposition and hypothetical weighted shocks."""
    if returns is None or returns.empty or not weights:
        return {"status": "INSUFFICIENT_DATA", "reason": "No return matrix or research weights."}
    names = [name for name in weights if name in returns.columns]
    if not names:
        return {"status": "INSUFFICIENT_DATA", "reason": "No weighted assets overlap the return matrix."}
    frame = returns[names].apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    if len(frame) < 30:
        return {"status": "INSUFFICIENT_DATA", "reason": f"Only {len(frame)} complete observations; 30 required."}
    raw = pd.Series({name: float(weights[name]) for name in names})
    gross = float(raw.abs().sum())
    if not np.isfinite(gross) or gross <= 0:
        return {"status": "INSUFFICIENT_DATA", "reason": "Research weights have zero or invalid gross exposure."}
    w = raw / gross
    covariance = frame.cov()
    cov_w = covariance.dot(w)
    variance = float(w.dot(cov_w))
    volatility = float(np.sqrt(max(variance, 0.0)))
    component = (w * cov_w / volatility) if volatility > 0 else w * 0.0
    concentration = (w.abs() / w.abs().sum()) ** 2
    scenarios = scenarios or {
        "BROAD_RISK_OFF": {name: -5.0 for name in names},
        "SEVERE_RISK_OFF": {name: -12.0 for name in names},
    }
    stress_rows = []
    for scenario_name, shocks in scenarios.items():
        missing = [name for name in names if name not in shocks]
        if missing:
            stress_rows.append({"scenario": str(scenario_name), "portfolio_shock_pct": None,
                                "coverage": len(names) - len(missing), "missing_assets": missing,
                                "status": "INCOMPLETE_SCENARIO"})
            continue
        shock_series = pd.Series({name: float(shocks[name]) for name in names})
        if not np.isfinite(shock_series.to_numpy()).all():
            stress_rows.append({"scenario": str(scenario_name), "portfolio_shock_pct": None,
                                "coverage": len(names), "missing_assets": [], "status": "INVALID_SCENARIO"})
            continue
        stress_rows.append({"scenario": str(scenario_name),
                            "portfolio_shock_pct": round(float(w.dot(shock_series)), 10),
                            "coverage": len(names), "missing_assets": [], "status": "COMPLETED"})
    return {
        "status": "COMPLETED", "observations": len(frame),
        "normalized_weights": w.to_dict(), "gross_exposure_weight_units": gross,
        "concentration_hhi": float(concentration.sum()),
        "effective_number_of_positions": float(1.0 / concentration.sum()),
        "largest_absolute_weight_pct": float(w.abs().max() * 100),
        "historical_volatility_period_pct": volatility,
        "component_risk_pct_points": component.to_dict(),
        "risk_contribution_pct": (component / volatility * 100).to_dict() if volatility > 0 else {name: 0.0 for name in names},
        "stress_scenarios": pd.DataFrame(stress_rows),
        "note": "Historical covariance decomposition and hypothetical shocks only. Stress scenarios have no assigned probabilities and do not model leverage, margin, liquidation, funding, fees or execution.",
    }
