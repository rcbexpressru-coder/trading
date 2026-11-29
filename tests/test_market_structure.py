import pandas as pd
import pytest

from vxnqr.market_structure import add_market_structure


def test_swing_pivot_is_only_reported_after_right_bars():
    candles = pd.DataFrame({
        "high": [5, 7, 9, 12, 9, 8, 7, 8, 9],
        "low":  [3, 4, 5, 6, 5, 4, 3, 4, 5],
        "close": [4, 6, 8, 10, 8, 7, 6, 7, 8],
    })
    result = add_market_structure(candles, left_bars=2, right_bars=2)
    assert pd.isna(result.loc[3, "swing_high"])
    assert result.loc[5, "swing_high"] == pytest.approx(12.0)
    assert result.loc[5, "swing_high_type"] == "SH"


def test_close_break_is_labeled_as_structure_event():
    candles = pd.DataFrame({
        "high": [5, 7, 9, 12, 9, 8, 7, 13, 14, 13, 12],
        "low":  [3, 4, 5, 6, 5, 4, 3, 5, 6, 5, 4],
        "close": [4, 6, 8, 10, 8, 7, 6, 12.5, 13, 12, 11],
    })
    result = add_market_structure(candles, left_bars=2, right_bars=2)
    events = result["structure_event"].dropna().tolist()
    assert "Bullish BOS" in events


def test_invalid_pivot_window_is_rejected():
    candles = pd.DataFrame({"high": [2], "low": [1], "close": [1.5]})
    with pytest.raises(ValueError, match="positive"):
        add_market_structure(candles, left_bars=0)
