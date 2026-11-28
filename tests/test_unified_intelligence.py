import pandas as pd

from vxnqr.unified_intelligence import build_market_intelligence_matrix


def _base():
    return {
        "regime": {"state": "TRENDING_UP", "trend_state": "TRENDING_UP"},
        "confluence": {"state": "BULLISH_CONFLUENCE", "directional_balance": 60},
        "anomaly": {"level": "NORMAL", "coverage": 4, "coverage_total": 4},
        "liquidity": {"state": "TIGHT"},
        "positioning": {"participation": "MIXED_OR_FLAT", "funding_bias": "POSITIVE"},
        "funding": {"state": "NORMAL"},
        "volume": {"state": "NORMAL"},
        "volatility": {"state": "NORMAL"},
        "relative_strength": {"change_pct": 2.1, "rank": 2},
    }


def test_matrix_combines_directional_evidence_and_context():
    result = build_market_intelligence_matrix({"BTCUSDT": _base()})
    row = result["rows"][0]
    assert row["direction"] == "BULLISH_LEAN"
    assert row["assessment"] == "DIRECTIONAL_LEAN"
    assert row["coverage"] == 9
    assert row["coverage_pct"] == 100.0


def test_non_directional_funding_and_liquidity_never_cast_directional_votes():
    item = _base()
    item["confluence"] = {"state": "NEUTRAL", "directional_balance": 0}
    item["regime"] = {"state": "RANGE_BOUND", "trend_state": "RANGING"}
    item["funding"] = {"state": "SPIKE"}
    item["liquidity"] = {"state": "WIDE"}
    row = build_market_intelligence_matrix({"ETHUSDT": item})["rows"][0]
    assert row["direction"] == "MIXED_OR_NEUTRAL"
    assert row["directional_balance"] == 0
    assert len(row["risk_flags"]) >= 2


def test_matrix_exposes_conflicts_and_missing_domains():
    item = _base()
    item["regime"] = {"state": "TRENDING_DOWN", "trend_state": "TRENDING_DOWN"}
    item["funding"] = {}
    item["relative_strength"] = {}
    row = build_market_intelligence_matrix({"BTCUSDT": item})["rows"][0]
    assert row["assessment"] == "DIRECTIONAL_CONFLICT"
    assert row["conflicts"]
    assert "funding" in row["missing_domains"]
    assert "relative_strength" in row["missing_domains"]


def test_matrix_marks_low_coverage_without_fabricating_direction():
    row = build_market_intelligence_matrix({
        "NEWCOINUSDT": {"anomaly": {"level": "INSUFFICIENT_DATA", "coverage": 0}}
    })["rows"][0]
    assert row["assessment"] == "LOW_EVIDENCE"
    assert row["direction"] == "UNRESOLVED"
    assert row["coverage"] == 0


def test_volatility_is_counted_in_coverage_and_missing_volatility_is_visible():
    item = _base()
    item.pop("volatility")
    row = build_market_intelligence_matrix({"BTCUSDT": item})["rows"][0]
    assert row["coverage_total"] == 9
    assert row["coverage"] == 8
    assert "volatility" in row["missing_domains"]
