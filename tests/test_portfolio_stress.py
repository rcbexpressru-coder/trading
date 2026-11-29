import numpy as np
import pandas as pd
from vxnqr.portfolio_stress import portfolio_stress


def test_component_risk_and_user_stress_are_reported():
    rng = np.random.default_rng(32)
    base = rng.normal(0, 1, 200)
    frame = pd.DataFrame({"BTCUSDT": base, "ETHUSDT": base * 0.8 + rng.normal(0, .2, 200)})
    result = portfolio_stress(frame, {"BTCUSDT": .6, "ETHUSDT": .4},
                              {"shock": {"BTCUSDT": -10, "ETHUSDT": -20}})
    assert result["status"] == "COMPLETED"
    assert result["concentration_hhi"] > 0.5
    assert result["effective_number_of_positions"] < 2
    assert result["stress_scenarios"].iloc[0]["portfolio_shock_pct"] == -14.0
    assert abs(sum(result["risk_contribution_pct"].values()) - 100) < 1e-8


def test_incomplete_stress_is_not_silently_filled():
    frame = pd.DataFrame({"BTC": np.arange(40, dtype=float)})
    result = portfolio_stress(frame, {"BTC": 1}, {"partial": {}})
    assert result["stress_scenarios"].iloc[0]["status"] == "INCOMPLETE_SCENARIO"
