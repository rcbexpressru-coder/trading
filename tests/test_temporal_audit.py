import numpy as np
import pandas as pd

from vxnqr.temporal_audit import audit_candle_integrity, audit_prefix_invariance


def _candles(n=320):
    close = 100 + np.cumsum(np.sin(np.arange(n) / 7) * .2 + .03)
    return pd.DataFrame({
        "open_time": pd.date_range("2025-01-01", periods=n, freq="h", tz="UTC"),
        "open": close - .1, "high": close + .5, "low": close - .5,
        "close": close, "volume": np.full(n, 100.0),
    })


def test_builtin_indicators_and_confirmed_structure_are_prefix_invariant():
    result = audit_prefix_invariance(_candles())
    assert result["status"] == "PASS"
    assert result["mismatch_count"] == 0
    assert result["comparisons"] > 0


def test_auditor_detects_deliberate_future_leakage():
    def leaky_builder(frame):
        out = frame.copy()
        out["future_close"] = out["close"].shift(-1)
        return out
    result = audit_prefix_invariance(_candles(), feature_builder=leaky_builder,
                                     feature_columns=("future_close",), min_prefix=220)
    assert result["status"] == "LOOKAHEAD_OR_NONCAUSAL_FEATURE_DETECTED"
    assert result["mismatch_count"] > 0


def test_candle_integrity_detects_duplicate_times():
    frame = _candles(10)
    frame.loc[9, "open_time"] = frame.loc[8, "open_time"]
    assert audit_candle_integrity(frame)["status"] == "DATA_INTEGRITY_ISSUES"
