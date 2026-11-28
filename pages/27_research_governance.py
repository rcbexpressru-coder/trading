import streamlit as st
from datetime import datetime, timezone
from uuid import uuid4
from vxnqr.config import SETTINGS
from vxnqr.storage import MarketStore
from vxnqr.governance import promotion_gate

st.set_page_config(page_title="VXNQR — Research Governance",page_icon="⚖️",layout="wide")
st.title("VXNQR :: Research Governance")
st.caption("Stage 27 • pre-registration, immutable versions and human-controlled evidence gates")
store=MarketStore(SETTINGS.db_path)
with st.form("register_hypothesis"):
    title=st.text_input("Hypothesis title")
    hypothesis=st.text_area("Falsifiable hypothesis")
    rationale=st.text_area("Mechanism / rationale")
    falsification=st.text_area("What observation would disprove it?")
    dataset=st.text_input("Universe and data sources",value="Binance public USDT perpetuals")
    horizon=st.text_input("Outcome horizon",value="1h / 4h / 24h")
    costs=st.text_input("Cost assumptions",value="Explicit spread, fees, slippage and funding sensitivity")
    submitted=st.form_submit_button("Register hypothesis")
if submitted:
    if not all(x.strip() for x in (title,hypothesis,rationale,falsification,dataset,horizon,costs)):
        st.error("Complete every field before registration.")
    else:
        now=datetime.now(timezone.utc).isoformat()
        store.register_hypothesis({"id":str(uuid4()),"version":1,"title":title,"hypothesis":hypothesis,
          "rationale":rationale,"falsification":falsification,"dataset":dataset,"horizon":horizon,
          "cost_assumptions":costs,"created_at":now,"updated_at":now})
        st.success("Hypothesis registered. This records the plan; it does not validate the claim.")
hypotheses=store.research_hypotheses()
st.subheader("Registered research ledger")
st.dataframe(hypotheses,width="stretch",hide_index=True)
st.subheader("Promotion gate review")
if not hypotheses.empty:
    selected=st.selectbox("Hypothesis",hypotheses["id"].tolist(),format_func=lambda x: hypotheses.loc[hypotheses.id==x,"title"].iloc[0])
    with st.form("gate_review"):
        registered=st.checkbox("Hypothesis registered before this evaluation",value=True)
        oos=st.checkbox("Out-of-sample evaluation completed")
        events=st.number_input("Resolved independent-ish events",min_value=0,value=0)
        expectancy=st.number_input("Net expectancy per event (%)",value=0.0,format="%.5f")
        costs_ok=st.checkbox("Survives conservative cost stress")
        robust=st.checkbox("Purged validation / robustness reviewed")
        data_ok=st.checkbox("No critical data-quality issue")
        shadow=st.checkbox("Prospective shadow observations reviewed")
        review=st.form_submit_button("Evaluate gates")
    if review:
        result=promotion_gate({"registered_hypothesis":registered,"out_of_sample":oos,"resolved_events":events,
          "net_expectancy_pct":expectancy,"cost_stress_survives":costs_ok,"robustness_reviewed":robust,
          "critical_data_quality_issue":not data_ok,"prospective_shadow_reviewed":shadow})
        st.write(result["status"]); st.json(result)
        store.record_research_decision(selected,1,result["status"],result)
st.subheader("Decision history")
st.dataframe(store.research_decisions(),width="stretch",hide_index=True)
st.caption("Passing gates only permits human review. No strategy is auto-approved, activated or traded.")
