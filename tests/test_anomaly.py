from vxnqr.anomaly import assess_market_anomaly


def test_all_five_inputs_contribute_explainable_points():
    result = assess_market_anomaly(
        {"state": "SPIKE", "multiple": 3.2}, {"state": "HIGH", "percentile": 96.0},
        {"state": "WIDE", "spread_bps": 24.0}, {"open_interest_change_pct": 9.5},
        {"state": "SPIKE", "change_bps": 2.5, "current_rate": 0.0005},
    )
    assert result["level"] == "HIGH"
    assert result["score"] == 100
    assert result["coverage"] == 4
    assert {item["name"] for item in result["components"]} == {"volume", "volatility", "liquidity", "funding", "open_interest"}


def test_anomaly_requires_two_available_primary_inputs():
    result = assess_market_anomaly({"state": "SPIKE", "multiple": 3.0}, {"state": "INSUFFICIENT_DATA"}, {"state": "INSUFFICIENT_DATA"}, funding={"state": "INSUFFICIENT_DATA"})
    assert result["level"] == "INSUFFICIENT_DATA"
    assert result["score"] == 30


def test_normal_conditions_produce_no_alert():
    result = assess_market_anomaly({"state": "NORMAL"}, {"state": "NORMAL"}, {"state": "TIGHT"}, funding={"state": "NORMAL", "change_bps": 0.1, "current_rate": 0.0001})
    assert result["level"] == "NORMAL"
    assert result["score"] == 0
    assert result["components"] == []
