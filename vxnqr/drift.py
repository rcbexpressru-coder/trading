"""Stage 26: descriptive monitoring for changes in observed feature distributions."""
from __future__ import annotations

import numpy as np
import pandas as pd


def assess_feature_drift(reference: pd.DataFrame, recent: pd.DataFrame,
                         min_samples: int = 30) -> pd.DataFrame:
    """Compare recent numeric observations with a prior reference window.

    PSI and robust median displacement are diagnostics, not hypothesis tests,
    causal explanations, or forecasts. The reference window defines the bins.
    """
    if reference is None or recent is None or reference.empty or recent.empty:
        return pd.DataFrame(columns=[
            "feature", "reference_n", "recent_n", "reference_median",
            "recent_median", "robust_shift", "psi", "status",
        ])
    rows = []
    columns = sorted(set(reference.columns) & set(recent.columns))
    for feature in columns:
        ref = pd.to_numeric(reference[feature], errors="coerce").replace(
            [np.inf, -np.inf], np.nan).dropna()
        cur = pd.to_numeric(recent[feature], errors="coerce").replace(
            [np.inf, -np.inf], np.nan).dropna()
        if len(ref) < min_samples or len(cur) < min_samples:
            rows.append({
                "feature": feature, "reference_n": len(ref), "recent_n": len(cur),
                "reference_median": ref.median() if len(ref) else np.nan,
                "recent_median": cur.median() if len(cur) else np.nan,
                "robust_shift": np.nan, "psi": np.nan,
                "status": "INSUFFICIENT_DATA",
            })
            continue
        median = float(ref.median())
        mad = float((ref - median).abs().median())
        scale = 1.4826 * mad
        displacement = (float(cur.median()) - median) / scale if scale > 1e-12 else (
            0.0 if abs(float(cur.median()) - median) <= 1e-12 else np.nan
        )
        quantiles = np.unique(np.quantile(ref, np.linspace(0, 1, 11)))
        if len(quantiles) < 2:
            psi = 0.0 if np.allclose(cur.to_numpy(), ref.to_numpy()[:1]) else np.nan
        else:
            edges = np.concatenate(([-np.inf], quantiles[1:-1], [np.inf]))
            ref_counts = np.histogram(ref, bins=edges)[0].astype(float)
            cur_counts = np.histogram(cur, bins=edges)[0].astype(float)
            ref_pct = np.clip(ref_counts / max(ref_counts.sum(), 1), 1e-4, None)
            cur_pct = np.clip(cur_counts / max(cur_counts.sum(), 1), 1e-4, None)
            psi = float(np.sum((cur_pct - ref_pct) * np.log(cur_pct / ref_pct)))
        material = (np.isfinite(psi) and psi >= 0.25) or (
            np.isfinite(displacement) and abs(displacement) >= 1.5
        )
        watch = (np.isfinite(psi) and psi >= 0.10) or (
            np.isfinite(displacement) and abs(displacement) >= 0.75
        )
        status = "MATERIAL_SHIFT" if material else "WATCH" if watch else "NO_LARGE_SHIFT_DETECTED"
        rows.append({
            "feature": feature, "reference_n": len(ref), "recent_n": len(cur),
            "reference_median": median, "recent_median": float(cur.median()),
            "robust_shift": round(float(displacement), 4) if np.isfinite(displacement) else np.nan,
            "psi": round(psi, 4) if np.isfinite(psi) else np.nan,
            "status": status,
        })
    return pd.DataFrame(rows).sort_values(
        ["status", "feature"], ascending=[True, True]
    ).reset_index(drop=True)
