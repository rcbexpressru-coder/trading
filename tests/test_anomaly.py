from vxnqr.anomaly import assess_market_anomaly


def test_combined_anomaly_is_explainable_and_capped():
    result = assess_market_anomaly(
        {"state": "SPIKE", "multiple": 3.2},
        {"state": "HIGH", "percentile": 96.0},
        {"state": "WIDE", "spread_bps": 24.0},
        {"open_interest_change_pct": 6.5},
    )
    assert result["level"] == "HIGH"
    assert result["score"] == 100
    assert result["coverage"] == 3
    assert len(result["components"]) == 4
    assert "Volume spike" in result["explanation"]
    assert "Wide quoted spread" in result["explanation"]


def test_anomaly_requires_two_available_primary_inputs():
    result = assess_market_anomaly(
        {"state": "SPIKE", "multiple": 3.0},
        {"state": "INSUFFICIENT_DATA"},
        {"state": "INSUFFICIENT_DATA"},
    )
    assert result["level"] == "INSUFFICIENT_DATA"
    assert result["score"] == 35


def test_normal_conditions_produce_no_alert():
    result = assess_market_anomaly(
        {"state": "NORMAL", "multiple": 1.0},
        {"state": "NORMAL", "percentile": 50.0},
        {"state": "TIGHT", "spread_bps": 2.0},
    )
    assert result["level"] == "NORMAL"
    assert result["score"] == 0
    assert result["components"] == []
