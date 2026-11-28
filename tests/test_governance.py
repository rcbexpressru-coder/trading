import pytest
from vxnqr.governance import promotion_gate


def test_gate_requires_all_evidence_and_never_auto_approves():
    metrics = dict(registered_hypothesis=True,out_of_sample=True,resolved_events=150,
        net_expectancy_pct=.2,cost_stress_survives=True,robustness_reviewed=True,
        critical_data_quality_issue=False,prospective_shadow_reviewed=True)
    result=promotion_gate(metrics)
    assert result["status"]=="ELIGIBLE_FOR_HUMAN_REVIEW"
    assert "human review only" in result["note"]


def test_gate_blocks_missing_evidence():
    result=promotion_gate({"registered_hypothesis":True})
    assert result["status"]=="NOT_ELIGIBLE"
    assert len(result["failed_gates"]) >= 7
