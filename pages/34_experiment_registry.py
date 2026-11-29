import json
from uuid import uuid4
import streamlit as st
from vxnqr.config import SETTINGS
from vxnqr.storage import MarketStore
from vxnqr.experiments import build_dataset_manifest, build_experiment_record

st.set_page_config(page_title="VXNQR — Experiment Registry", page_icon="🧪", layout="wide")
st.title("VXNQR :: Reproducible Experiment Registry")
st.caption("Stage 34 • hypothesis-linked runs, exact code revision and immutable evidence dataset identity")
store = MarketStore(SETTINGS.db_path)
hypotheses = store.research_hypotheses()
if hypotheses.empty:
    st.info("Register a falsifiable hypothesis on Stage 27 before recording an experiment.")
    st.stop()
with st.form("experiment_manifest"):
    hypothesis_id = st.selectbox("Registered hypothesis", hypotheses["id"].tolist(),
        format_func=lambda value: hypotheses.loc[hypotheses.id == value, "title"].iloc[0])
    hypothesis_version = int(hypotheses.loc[hypotheses.id == hypothesis_id, "version"].iloc[0])
    strategy_name = st.text_input("Strategy / research model name")
    strategy_version = st.text_input("Strategy version")
    code_revision = st.text_input("Exact Git commit SHA (7–40 hex characters)")
    timeframe = st.selectbox("Evidence timeframe", ["1h", "4h"], index=0)
    horizon = st.text_input("Evaluation horizon", value="24h")
    costs = st.text_input("Cost assumptions", value="Fees + spread + slippage + funding sensitivity")
    symbols = st.multiselect("Dataset assets", sorted(set(SETTINGS.symbols)), default=sorted(set(SETTINGS.symbols)))
    parameters_text = st.text_area("Parameter manifest (JSON object)", value="{}")
    metrics_text = st.text_area("Research metrics (JSON object; user-entered, not independently verified)", value="{}")
    submitted = st.form_submit_button("Register immutable experiment")
if submitted:
    try:
        parameters = json.loads(parameters_text)
        metrics = json.loads(metrics_text)
        if not symbols:
            raise ValueError("Select at least one asset.")
        frames = [store.intelligence_snapshots(symbol, timeframe=timeframe, limit=500) for symbol in symbols]
        dataset = build_dataset_manifest(frames, symbols, timeframe)
        if dataset is None:
            raise ValueError("No Stage 30 evidence bundles exist for the selected assets/timeframe yet.")
        record = build_experiment_record(
            experiment_id=str(uuid4()), hypothesis_id=hypothesis_id,
            hypothesis_version=hypothesis_version, strategy_name=strategy_name,
            strategy_version=strategy_version, code_revision=code_revision,
            timeframe=timeframe, horizon=horizon, cost_assumptions=costs,
            parameters=parameters, dataset_manifest=dataset, metrics=metrics,
        )
        store.register_research_experiment(record)
        st.success("Experiment manifest registered. This records provenance; it does not validate the metrics or approve a strategy.")
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        st.error(str(exc))
experiments = store.research_experiments()
st.subheader("Immutable experiment ledger")
if experiments.empty:
    st.info("No experiment manifests registered yet.")
else:
    st.dataframe(experiments[["experiment_id", "hypothesis_id", "hypothesis_version", "strategy_name", "strategy_version", "code_revision", "timeframe", "horizon", "dataset_manifest_sha256", "created_at", "status"]], width="stretch", hide_index=True)
    selected = st.selectbox("Inspect experiment", experiments["experiment_id"].tolist())
    row = experiments.loc[experiments.experiment_id == selected].iloc[0]
    st.json({"dataset_manifest": row["dataset_manifest"], "parameters": row["parameters"], "metrics": row["metrics"]})
st.caption("The registry binds user-entered research metrics to a hypothesis, Git revision, parameter manifest and Stage 30 snapshot digest set. It does not execute strategies or independently certify submitted results.")
