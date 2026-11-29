import numpy as np
import pandas as pd

from vxnqr.drift import assess_feature_drift


def test_material_distribution_shift_is_flagged():
    reference = pd.DataFrame({"rsi": np.linspace(35, 55, 100), "atr_pct": np.linspace(0.5, 1.0, 100)})
    recent = pd.DataFrame({"rsi": np.linspace(65, 85, 100), "atr_pct": np.linspace(0.5, 1.0, 100)})
    result = assess_feature_drift(reference, recent)
    rsi = result.set_index("feature").loc["rsi"]
    assert rsi["status"] == "MATERIAL_SHIFT"
    assert rsi["psi"] >= 0.25


def test_small_samples_are_not_classified_as_stable():
    result = assess_feature_drift(pd.DataFrame({"x": range(10)}), pd.DataFrame({"x": range(10)}))
    assert result.iloc[0]["status"] == "INSUFFICIENT_DATA"


def test_missing_and_non_numeric_features_are_safe():
    result = assess_feature_drift(
        pd.DataFrame({"x": ["a"] * 40}), pd.DataFrame({"x": ["b"] * 40})
    )
    assert result.iloc[0]["status"] == "INSUFFICIENT_DATA"
