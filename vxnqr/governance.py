"""Stage 27: versioned hypothesis registration and conservative promotion gates."""
from __future__ import annotations


def promotion_gate(metrics: dict) -> dict:
    """Evaluate explicit research safeguards; never auto-promote a strategy."""
    checks = {
        "registered_hypothesis": bool(metrics.get("registered_hypothesis")),
        "out_of_sample": bool(metrics.get("out_of_sample")),
        "resolved_events": int(metrics.get("resolved_events", 0)) >= 100,
        "positive_net_expectancy": float(metrics.get("net_expectancy_pct", 0) or 0) > 0,
        "cost_stress_survives": bool(metrics.get("cost_stress_survives")),
        "robustness_reviewed": bool(metrics.get("robustness_reviewed")),
        "no_critical_data_quality_issue": not bool(metrics.get("critical_data_quality_issue")),
        "prospective_shadow_reviewed": bool(metrics.get("prospective_shadow_reviewed")),
    }
    failed = [name for name, passed in checks.items() if not passed]
    return {
        "status": "ELIGIBLE_FOR_HUMAN_REVIEW" if not failed else "NOT_ELIGIBLE",
        "checks": checks, "failed_gates": failed,
        "note": "Passing gates permits independent human review only; it is not an approval, deployment instruction, or evidence of future profitability.",
    }
