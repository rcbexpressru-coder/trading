import asyncio
from datetime import datetime, timezone

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
from streamlit_autorefresh import st_autorefresh

from vxnqr.config import SETTINGS
from vxnqr.anomaly import assess_market_anomaly
from vxnqr.advanced_intelligence import analyze_cross_asset_relationships, analyze_volatility_clustering, summarize_market_stress
from vxnqr.adaptive_intelligence import analyze_adaptive_volume
from vxnqr.price_action import calculate_fibonacci_levels, detect_candlestick_patterns
from vxnqr.auction_intelligence import calculate_rolling_vwap, calculate_volume_profile, identify_price_zones
from vxnqr.confluence import analyze_confluence
from vxnqr.research import evaluate_confluence_history
from vxnqr.regime import classify_market_regime, evaluate_regime_conditioned_history
from vxnqr.validation import evaluate_anomaly_history
from vxnqr.unified_intelligence import build_market_intelligence_matrix
from vxnqr.order_flow import analyze_taker_flow, analyze_order_book, summarize_liquidations
from vxnqr.transmission import analyze_market_transmission
from vxnqr.scenario_intelligence import build_conditional_scenarios
from vxnqr.scenario_calibration import evaluate_scenario_history
from vxnqr.exchange import PublicFuturesClient
from vxnqr.indicators import add_indicators
from vxnqr.intelligence import analyze_multi_timeframe, analyze_timeframe
from vxnqr.market_intelligence import analyze_funding_activity, analyze_futures_positioning, analyze_liquidity, analyze_volatility, analyze_volume_activity, calculate_correlation_matrix, detect_market_regime, relative_strength, summarize_market_breadth
from vxnqr.market_structure import add_market_structure
from vxnqr.storage import MarketStore
from vxnqr.universe import select_usdt_perpetuals

st.set_page_config(page_title="VXNQR Crypto Intelligence", page_icon="📡", layout="wide")
st.title("VXNQR :: Crypto Intelligence Engine")
st.caption("Stages 2–13 — scenario-based market intelligence and historical calibration • public data only • read-only")

@st.cache_data(ttl=300, show_spinner=False)
def discover_dashboard_universe():
    async def _load():
        async with PublicFuturesClient(SETTINGS.base_url, SETTINGS.http_timeout) as api:
            info, tickers = await asyncio.gather(api.exchange_info(), api.ticker_24h())
            return select_usdt_perpetuals(
                info, tickers, limit=SETTINGS.max_symbols,
                min_quote_volume=SETTINGS.min_quote_volume, pinned=SETTINGS.symbols,
            )
    try:
        return asyncio.run(_load())
    except Exception as exc:
        st.warning(f"Live coin-universe discovery unavailable; showing configured symbols. {exc}")
        return list(SETTINGS.symbols)


universe_choices = discover_dashboard_universe()

with st.sidebar:
    choices = list(dict.fromkeys(universe_choices + list(SETTINGS.symbols)))
    symbols = st.multiselect("Symbols", choices, default=list(SETTINGS.symbols))
    tf = st.selectbox("Timeframe", ["1m", "5m", "15m", "1h", "4h"], index=2)
    refresh = st.selectbox("Refresh seconds", [15, 30, 60], index=0)
    st.caption("No exchange keys, order endpoints, or trading functionality.")

st_autorefresh(interval=refresh * 1000, key="vxnqr_refresh")
store = MarketStore(SETTINGS.db_path)


async def fetch(symbol_list):
    out = {}
    async with PublicFuturesClient(SETTINGS.base_url, SETTINGS.http_timeout) as api:
        for symbol in symbol_list:
            try:
                out[symbol] = await asyncio.gather(
                    api.premium(symbol), api.depth(symbol), api.open_interest(symbol)
                )
            except Exception as exc:
                out[symbol] = exc
    return out


if not symbols:
    st.info("Select one or more symbols.")
    st.stop()

with st.spinner("Fetching public market data"):
    live = asyncio.run(fetch(symbols))
    for symbol, result in live.items():
        if isinstance(result, Exception):
            st.warning(f"{symbol}: {result}")
        else:
            store.save_snapshot(symbol, result[0], result[1], result[2])

snaps = store.snapshots()
if not snaps.empty:
    shown = snaps[snaps.symbol.isin(symbols)]
    cards = st.columns(min(4, max(1, len(shown))))
    for i, (_, row) in enumerate(shown.iterrows()):
        with cards[i % len(cards)]:
            st.metric(row.symbol, f"{row.mark_price:,.4f}", f"Funding {row.funding_rate:.5%}")

st.subheader("Latest futures intelligence")
st.caption("Funding is the latest reported rate; open interest is the current contract quantity; basis is mark versus index price.")
if not snaps.empty:
    view = snaps[snaps.symbol.isin(symbols)].copy()
    view["spread_bps"] = (view.best_ask - view.best_bid) / view.mark_price * 10000
    st.dataframe(view, width="stretch", hide_index=True)
else:
    st.info("No snapshots available yet.")

st.subheader("Market-wide coin scanner")
st.caption(
    "Liquidity-filtered USDT perpetuals ranked by 24h relative strength, with unusual volume, volatility percentiles, "
    "ADX-based regimes, quoted spread/depth, funding and open-interest context. Descriptive only—not trade instructions."
)
scan_rows = []
scan_1h = {}
anomaly_records = []
anomaly_by_symbol = {}
volatility_clusters = {}
confluence_by_symbol = {}
regime_by_symbol = {}
matrix_inputs = {}
for scan_symbol in universe_choices:
    one_hour_candles = store.candles(scan_symbol, "1h", 500)
    scan_1h[scan_symbol] = one_hour_candles
relative = relative_strength(scan_1h, lookback=24)
snapshot_by_symbol = snaps.set_index("symbol").to_dict("index") if not snaps.empty else {}
for scan_symbol in universe_choices:
    one_hour = analyze_timeframe(scan_1h[scan_symbol])
    four_hour = analyze_timeframe(store.candles(scan_symbol, "4h", 500))
    volume = analyze_volume_activity(scan_1h[scan_symbol], lookback=20)
    adaptive_volume = analyze_adaptive_volume(scan_1h[scan_symbol])
    volatility = analyze_volatility(scan_1h[scan_symbol], period=14, lookback=100)
    regime = detect_market_regime(scan_1h[scan_symbol], period=14)
    oi_history = store.open_interest_history(scan_symbol, period="1h", limit=500)
    snapshot = snapshot_by_symbol.get(scan_symbol, {})
    positioning = analyze_futures_positioning(
        scan_1h[scan_symbol], oi_history, snapshot.get("funding_rate"), lookback=24
    )
    liquidity_history = store.snapshot_history(scan_symbol, limit=100)
    liquidity = analyze_liquidity(snapshot, liquidity_history)
    funding_history = store.funding_history(scan_symbol, limit=100)
    funding_activity = analyze_funding_activity(funding_history, lookback=20, min_observations=8)
    anomaly = assess_market_anomaly(volume, volatility, liquidity, positioning, funding_activity)
    anomaly_by_symbol[scan_symbol] = anomaly
    volatility_clusters[scan_symbol] = analyze_volatility_clustering(scan_1h[scan_symbol])
    confluence = analyze_confluence({
        "1h": scan_1h[scan_symbol],
        "4h": store.candles(scan_symbol, "4h", 500),
    })
    confluence_by_symbol[scan_symbol] = confluence
    regime_context = classify_market_regime(
        scan_1h[scan_symbol], anomaly_level=anomaly["level"]
    )
    regime_by_symbol[scan_symbol] = regime_context
    matrix_inputs[scan_symbol] = {
        "regime": regime_context, "confluence": confluence, "anomaly": anomaly,
        "liquidity": liquidity, "positioning": positioning, "funding": funding_activity,
        "volume": adaptive_volume, "volatility": volatility_clusters[scan_symbol],
        "relative_strength": relative.get(scan_symbol, {}),
    }
    closed_times = pd.to_datetime(one_hour_candles["close_time"], utc=True, errors="coerce") if not one_hour_candles.empty else pd.Series(dtype="datetime64[ns, UTC]")
    closed_times = closed_times.loc[closed_times.notna() & (closed_times <= pd.Timestamp.now(tz="UTC"))]
    latest_closed = closed_times.max() if not closed_times.empty else None
    if latest_closed is not None and anomaly["level"] in {"WATCH", "ELEVATED", "HIGH"}:
        anomaly_records.append({"symbol": scan_symbol, "source_time": latest_closed.isoformat(), "result": anomaly})
    scores = [value for value in (one_hour["score"], four_hour["score"]) if value is not None]
    rs = relative.get(scan_symbol, {})
    scan_rows.append({
        "Symbol": scan_symbol,
        "24h change %": rs.get("change_pct"),
        "Strength rank": rs.get("rank"),
        "1h trend": one_hour["trend"],
        "4h trend": four_hour["trend"],
        "1h momentum": one_hour["momentum"],
        "4h momentum": four_hour["momentum"],
        "Volume activity": volume["state"],
        "Volume x median": volume["multiple"],
        "Adaptive volume state": adaptive_volume["state"],
        "Adaptive volume x baseline": adaptive_volume["current_multiple"],
        "Adaptive spike threshold": adaptive_volume["spike_threshold"],
        "Adaptive volume robust z": adaptive_volume["robust_z"],
        "Adaptive baseline n": adaptive_volume["observations"],
        "Volatility": volatility["state"],
        "NATR %": volatility["natr_pct"],
        "Volatility percentile": volatility["percentile"],
        "Market regime": regime["regime"],
        "VXNQR regime": regime_context["state"],
        "ADX": regime["adx"],
        "Spread bps": liquidity["spread_bps"],
        "Liquidity": liquidity["state"],
        "Top-book notional": liquidity["top_book_notional"],
        "Spread vs median": liquidity["spread_multiple"],
        "Depth vs median": liquidity["depth_multiple"],
        "OI 24h change %": positioning["open_interest_change_pct"],
        "Price/OI context": positioning["participation"],
        "Funding bias": positioning["funding_bias"],
        "Funding anomaly": funding_activity["state"],
        "Funding change bps": funding_activity["change_bps"],
        "Anomaly level": anomaly["level"],
        "Anomaly score": anomaly["score"],
        "Anomaly explanation": anomaly["explanation"],
        "Anomaly coverage": str(anomaly["coverage"]) + "/" + str(anomaly["coverage_total"]),
        "Confluence": confluence["state"],
        "Directional balance": confluence["directional_balance"],
        "Evidence agreement %": confluence["agreement_pct"],
        "Evidence coverage": str(confluence["coverage"]) + "/" + str(confluence["coverage_total"]),
        "Conflicting evidence": len(confluence["conflicts"]),
        "1h volatility": one_hour["volatility"],
        "4h volatility": four_hour["volatility"],
        "Condition score": round(sum(scores) / len(scores), 1) if len(scores) == 2 else None,
        "Data": "Ready" if len(scores) == 2 else "Collecting / insufficient",
    })
market_stress_context = summarize_market_stress(anomaly_by_symbol, volatility_clusters)
for regime_symbol, regime_result in list(regime_by_symbol.items()):
    regime_by_symbol[regime_symbol] = classify_market_regime(
        scan_1h[regime_symbol],
        anomaly_level=anomaly_by_symbol.get(regime_symbol, {}).get("level"),
        market_stress_state=market_stress_context["state"],
    )
    for row in scan_rows:
        if row["Symbol"] == regime_symbol:
            row["VXNQR regime"] = regime_by_symbol[regime_symbol]["state"]
            break

for matrix_symbol in matrix_inputs:
    matrix_inputs[matrix_symbol]["regime"] = regime_by_symbol.get(matrix_symbol, matrix_inputs[matrix_symbol]["regime"])
matrix_result = build_market_intelligence_matrix(matrix_inputs, generated_at=datetime.now(timezone.utc).isoformat())
matrix_frame = matrix_result["frame"]
if not matrix_frame.empty:
    matrix_frame = matrix_frame.copy()
    matrix_frame["risk_flags"] = matrix_frame["risk_flags"].map(lambda values: " · ".join(values) if values else "None flagged")
    matrix_frame["conflicts"] = matrix_frame["conflicts"].map(lambda values: " · ".join(values) if values else "None")
    matrix_frame["missing_domains"] = matrix_frame["missing_domains"].map(lambda values: ", ".join(values) if values else "None")

scan_frame = pd.DataFrame(scan_rows)
if not scan_frame.empty:
    scan_frame = scan_frame.sort_values("Strength rank", ascending=True, na_position="last")
    st.dataframe(scan_frame, width="stretch", hide_index=True)
    st.subheader("Stage 6 — confluence and evidence engine")
    st.caption(
        "Weighted agreement across closed 1h/4h EMA structure, RSI/MACD momentum and confirmed 1h market structure. "
        "Directional balance and agreement are evidence summaries—not probabilities, forecasts or trade instructions. "
        "Missing inputs reduce coverage; opposing observations remain explicit."
    )
    confluence_rows = []
    for symbol, result in confluence_by_symbol.items():
        confluence_rows.append({
            "Symbol": symbol, "Confluence state": result["state"],
            "Directional balance": result["directional_balance"],
            "Agreement %": result["agreement_pct"],
            "Evidence coverage": f'{result["coverage"]}/{result["coverage_total"]}',
            "Bullish evidence weight": result["bullish_weight"],
            "Bearish evidence weight": result["bearish_weight"],
            "Disagreements": len(result["conflicts"]),
        })
    st.dataframe(pd.DataFrame(confluence_rows), width="stretch", hide_index=True)
    with st.expander("Confluence evidence ledger", expanded=False):
        for symbol, result in confluence_by_symbol.items():
            st.markdown(f"**{symbol} — {result['state']}**")
            if not result["components"]:
                st.write("Insufficient closed-candle history.")
            for item in result["components"]:
                label = "Bullish" if item["direction"] > 0 else "Bearish" if item["direction"] < 0 else "Neutral"
                st.write(f'{item["name"]}: {label} · weight {item["weight"]:.1f} · {item["evidence"]}')
            if result["conflicts"]:
                st.warning("Conflicting evidence: " + " | ".join(result["conflicts"]))
    store.sync_anomaly_events(anomaly_records, universe_choices)
    st.subheader("Explainable market anomaly monitor")
    st.caption(
        "Combines unusual volume, ATR-based volatility, funding-rate deviations, quoted-spread stress "
        "and open-interest changes. Scores are heuristic attention markers—not probabilities or forecasts. "
        "Funding is compared with the previous 20 settlement observations using a robust median/MAD baseline."
    )
    active_events = store.anomaly_events(limit=200, active_only=True)
    if active_events.empty:
        st.info("No active multi-input anomaly alerts. Missing inputs remain marked as insufficient data.")
    else:
        active_view = active_events[["symbol", "level", "score", "coverage", "explanation", "last_seen_at"]].copy()
        active_view.columns = ["Symbol", "Level", "Score", "Input coverage", "Evidence", "Last observed (UTC)"]
        st.dataframe(active_view, width="stretch", hide_index=True)
        with st.expander("Alert evidence details", expanded=False):
            for _, event in active_events.iterrows():
                st.markdown("**" + str(event["symbol"]) + " — " + str(event["level"]) + " (" + str(event["score"]) + "/100)**")
                for component in event["components"]:
                    st.write(component["name"] + ": " + component["evidence"] + " (+" + str(component["points"]) + ")")
    with st.expander("Historical anomaly events", expanded=False):
        history = store.anomaly_events(limit=200, active_only=False)
        if history.empty:
            st.info("No anomaly events have been recorded yet.")
        else:
            history_view = history[["symbol", "source_time", "level", "score", "coverage", "active", "explanation"]].copy()
            history_view.columns = ["Symbol", "Source candle (UTC)", "Level", "Score", "Coverage", "Active", "Evidence"]
            st.dataframe(history_view, width="stretch", hide_index=True)
else:
    st.info("No eligible contracts were discovered.")



st.subheader("Stage 9 — Unified Market Intelligence Matrix")
st.caption(
    "One per-symbol synthesis of regime, directional confluence, anomalies, quoted liquidity, "
    "futures positioning, funding, adaptive volume and relative strength. Directional lean is based only on "
    "confluence and regime trend; all other domains add context or risk flags, never hidden directional votes. "
    "Coverage is domain availability, not confidence or probability."
)
if not matrix_frame.empty:
    matrix_columns = [
        "symbol", "assessment", "direction", "directional_balance", "coverage",
        "coverage_pct", "regime", "confluence", "anomaly", "liquidity",
        "futures", "funding", "Adaptive volume", "volatility", "risk_flags", "conflicts", "missing_domains",
    ]
    matrix_view = matrix_frame.rename(columns={"volume": "Adaptive volume"})
    st.dataframe(matrix_view[matrix_columns], width="stretch", hide_index=True)
    with st.expander("Stage 9 — per-symbol evidence ledger", expanded=False):
        for item in matrix_result["rows"]:
            st.markdown(f'**{item["symbol"]} — {item["assessment"]} / {item["direction"]}**')
            st.caption(f'Coverage: {item["coverage"]}/{item["coverage_total"]} domains ({item["coverage_pct"]:.1f}%) · Generated {item["generated_at"]}')
            if item["evidence"]:
                for evidence_line in item["evidence"]:
                    st.write("• " + evidence_line)
            if item["risk_flags"]:
                st.warning("Context / risk flags: " + " | ".join(item["risk_flags"]))
            if item["conflicts"]:
                st.warning("Conflicts: " + " | ".join(item["conflicts"]))
            if item["missing_domains"]:
                st.info("Missing domains: " + ", ".join(item["missing_domains"]))
else:
    st.info("The intelligence matrix is waiting for eligible symbol data.")

st.subheader("Stage 10 — Order Flow & Liquidation Intelligence")
st.caption(
    "Aggressor-side volume is inferred from Binance kline taker-buy fields; order-book imbalance is a live top-10-level "
    "snapshot, not evidence of resting intent. Liquidations are observed force-order stream samples, not a complete tape. "
    "All three are contextual observations—not standalone directional signals. Run the collector with --loop to accumulate observed liquidation events."
)
flow_rows = []
for flow_symbol in symbols:
    live_result = live.get(flow_symbol)
    depth_data = live_result[1] if not isinstance(live_result, Exception) else None
    flow = analyze_taker_flow(store.candles(flow_symbol, tf, 100), lookback=20)
    book = analyze_order_book(depth_data, levels=10)
    liquidation = summarize_liquidations(store.liquidation_events(flow_symbol, limit=2000), minutes=15)
    flow_rows.append({
        "Symbol": flow_symbol, "Taker flow": flow["state"], "Taker delta %": flow["delta_pct"],
        "Buy volume %": flow["buy_ratio_pct"], "Flow candles": flow["coverage"],
        "Book balance": book["state"], "Book imbalance %": book["imbalance_pct"],
        "Spread bps": book["spread_bps"], "Top-10 bid USD": book["bid_notional"],
        "Top-10 ask USD": book["ask_notional"], "Liquidation context": liquidation["state"],
        "Observed events / 15m": liquidation["count"], "Long liquidations USD": liquidation["long_usd"],
        "Short liquidations USD": liquidation["short_usd"],
    })
    with st.expander(f"{flow_symbol} — Stage 10 evidence ledger", expanded=False):
        st.write("**Taker flow:** " + flow["evidence"])
        st.write("**Order book:** " + book["evidence"])
        st.write("**Liquidations:** " + liquidation["evidence"])
        st.caption("Force-order stream sampling is exchange-defined; missing events do not imply no liquidations occurred.")
if flow_rows:
    st.dataframe(pd.DataFrame(flow_rows), width="stretch", hide_index=True)
st.caption(
    "Interpretation guardrails: positive taker delta means more buyer-initiated volume in the selected closed candles; "
    "positive book imbalance means more quoted bid notional at capture time; SELL force orders are classified as long "
    "closures and BUY force orders as short closures. These measurements can diverge and can change rapidly."
)

st.subheader("Stage 11 — Cross-Asset Transmission & Rotation Radar")
st.caption(
    "Measures rolling co-movement with BTC, historical beta and 24-hour relative performance across the tracked universe. "
    "This is a dependency/rotation diagnostic—not a measure of actual capital flows, causation or predictive leadership."
)
transmission_frame, transmission_summary = analyze_market_transmission(
    scan_1h, benchmark="BTCUSDT", lookback=72, return_bars=24, min_observations=30
)
if transmission_summary["state"] != "READY":
    st.info("BTC benchmark history is not yet sufficient for cross-asset transmission analysis.")
else:
    tc1, tc2, tc3, tc4 = st.columns(4)
    tc1.metric("Eligible assets", transmission_summary["eligible"])
    tc2.metric("High BTC correlation", transmission_summary["high_correlation"])
    tc3.metric("Relative divergence", transmission_summary["divergent"])
    tc4.metric("Negative correlation", transmission_summary["negative_correlation"])
    if not transmission_frame.empty:
        st.dataframe(transmission_frame, width="stretch", hide_index=True)
st.caption(
    "Correlation and beta are rolling historical estimates and can change abruptly. Relative return is measured over "
    "the latest 24 closed 1h bars on aligned observations; the universe is liquidity-filtered, not the entire crypto market."
)

st.subheader("Stage 12 — Predictive Market Structure & Scenario Intelligence")
st.caption(
    "Conditional pathways built from closed-candle structure, ATR-normalized breakout levels, regime and confluence. "
    "No scenario has an assigned probability. Trigger levels describe conditions to monitor—not entries or instructions."
)
scenario_rows = []
scenario_details = {}
for scenario_symbol in universe_choices:
    scenario_result = build_conditional_scenarios(
        scan_1h.get(scenario_symbol, pd.DataFrame()),
        symbol=scenario_symbol,
        regime=regime_by_symbol.get(scenario_symbol),
        confluence=confluence_by_symbol.get(scenario_symbol),
        anomaly=anomaly_by_symbol.get(scenario_symbol),
    )
    scenario_details[scenario_symbol] = scenario_result
    if scenario_result["state"] != "READY":
        scenario_rows.append({
            "Symbol": scenario_symbol, "Context alignment": "INSUFFICIENT_DATA",
            "Risk context": "UNKNOWN", "Upside path": "INSUFFICIENT_DATA",
            "Downside path": "INSUFFICIENT_DATA", "Range path": "INSUFFICIENT_DATA",
            "ATR percentile": None,
        })
        continue
    states = {item["scenario"]: item["status"] for item in scenario_result["scenarios"]}
    scenario_rows.append({
        "Symbol": scenario_symbol, "Context alignment": scenario_result["context_alignment"],
        "Risk context": scenario_result["risk_context"],
        "Upside path": states["UPSIDE_RANGE_EXPANSION"],
        "Downside path": states["DOWNSIDE_RANGE_EXPANSION"],
        "Range path": states["RANGE_AUCTION_CONTINUATION"],
        "Volatility expansion": states["VOLATILITY_EXPANSION_RISK"],
        "Last close": scenario_result["current_price"], "ATR": scenario_result["atr"],
        "ATR percentile": scenario_result["atr_percentile"],
    })
if scenario_rows:
    st.dataframe(pd.DataFrame(scenario_rows), width="stretch", hide_index=True)
    with st.expander("Stage 12 — conditional scenario evidence ledger", expanded=False):
        for scenario_symbol, result in scenario_details.items():
            st.markdown(f"**{scenario_symbol} — {result['state']}**")
            if result["state"] != "READY":
                st.info("Insufficient closed-candle history for conditional scenarios.")
                continue
            st.caption(
                f"Context: {result['context_alignment']} · Risk: {result['risk_context']} · "
                f"Last close: {result['current_price']:.8g} · ATR: {result['atr']:.8g}"
            )
            for item in result["scenarios"]:
                st.write(
                    f"**{item['scenario']} — {item['status']}** · {item['condition']}"
                )
                st.write(
                    f"Trigger: {item['trigger'] if item['trigger'] is not None else 'Not applicable'} · "
                    f"Invalidation: {item['invalidation'] if item['invalidation'] is not None else 'Not applicable'} · "
                    f"Reference levels: {item['objective_1']} / {item['objective_2']}"
                )
                st.caption(item["evidence"])
            with st.expander(f"{scenario_symbol} — full scenario context", expanded=False):
                for line in result["evidence"]:
                    st.write("• " + line)
                st.warning(result["disclaimer"])
st.caption(
    "A triggered condition is not a forecast or a trade signal. Breakouts can fail, levels can gap, and scenario "
    "paths are conditional descriptions. Historical outcomes are not guarantees of future behavior."
)

st.subheader("Stage 13 — Scenario Memory & Walk-Forward Calibration")
st.caption(
    "Tests whether historical breakout conditions reached a defined ATR objective before invalidation. "
    "Each trigger is evaluated using prior-only data; future candles are used only to label the realized outcome. "
    "Same-candle target/stop collisions are ambiguous and excluded from resolved hit-rate denominators."
)
calibration_rows = []
for calibration_symbol in symbols:
    history_result = evaluate_scenario_history(
        store.candles(calibration_symbol, "1h", 500),
        lookback=24, horizon=24, max_events=100, min_resolved=30,
    )
    if history_result["state"] == "READY":
        for _, item in history_result["summary"].iterrows():
            calibration_rows.append({"Symbol": calibration_symbol, **item.to_dict()})
    else:
        calibration_rows.append({
            "Symbol": calibration_symbol, "Scenario": history_result["state"],
            "Events": history_result["event_count"], "Resolved": 0,
            "Sample quality": "INSUFFICIENT_HISTORY",
        })
if calibration_rows:
    st.dataframe(pd.DataFrame(calibration_rows), width="stretch", hide_index=True)
with st.expander("Stage 13 — methodology and event records", expanded=False):
    st.write(
        "A historical event occurs when a closed 1h candle closes beyond the previous 24-bar extreme by 0.15 ATR. "
        "The target is 1.5 ATR beyond the trigger; invalidation is 0.5 ATR back inside the prior range. "
        "The next 24 closed candles determine which level was reached first."
    )
    st.warning(
        "Historical target-first frequency is not a forecast or a probability of future success. "
        "The Wilson interval describes sampling uncertainty only; it does not correct for regime shifts, "
        "selection effects, fees, slippage, funding, or execution. Treat samples below 30 resolved events as low sample."
    )
st.caption(
    "This is scenario-path research, not a complete strategy backtest: it excludes position sizing, execution, "
    "fees, funding, slippage and portfolio constraints."
)

st.subheader("Stage 8 — regime-aware intelligence")
st.caption(
    "A contextual classification combining ADX trend structure, volatility clustering and anomaly/stress context. "
    "Regime labels describe the observed environment; they are not predictions. "
    f"Cross-sectional stress context: {market_stress_context['state']} "
    f"({market_stress_context['anomalous']}/{market_stress_context['eligible']} eligible symbols anomalous)."
)
regime_rows = []
for symbol, result in regime_by_symbol.items():
    regime_rows.append({
        "Symbol": symbol, "VXNQR regime": result["state"],
        "Trend context": result["trend_state"],
        "Volatility clustering": result["volatility_state"],
        "ADX": result["adx"], "Volatility ratio": result["volatility_ratio"],
        "Historical volatility percentile": result["historical_volatility_percentile"],
        "Stress context": result["stress_context"],
        "Evidence": " · ".join(result["evidence"]),
    })
if regime_rows:
    st.dataframe(pd.DataFrame(regime_rows), width="stretch", hide_index=True)
regime_counts = pd.Series([item["state"] for item in regime_by_symbol.values()]).value_counts()
if not regime_counts.empty:
    st.markdown("**Current universe regime breadth**")
    st.dataframe(regime_counts.rename_axis("Regime").reset_index(name="Symbols"),
                 width="stretch", hide_index=True)
with st.expander("Historical regime-conditioned research", expanded=False):
    regime_symbol = st.selectbox("Research symbol for regime history", symbols,
                                 key="vxnqr_regime_research_symbol")
    regime_step = st.selectbox("Regime sampling interval (hours)", [1, 2, 4, 6, 12],
                               index=2, key="vxnqr_regime_research_step")
    if st.button("Evaluate historical market regimes", key="vxnqr_run_regime_research"):
        with st.spinner("Reconstructing historical regimes from information available at each timestamp..."):
            regime_result = evaluate_regime_conditioned_history(
                store.candles(regime_symbol, "1h", 1000),
                step=int(regime_step), max_events=100,
            )
        if regime_result["insufficient_history"]:
            st.warning("At least 215 closed 1h candles are required for regime research.")
        elif regime_result["details"].empty:
            st.info("No eligible historical regime observations.")
        else:
            st.metric("Historical regime observations", regime_result["observations"])
            st.dataframe(regime_result["summary"], width="stretch", hide_index=True)
            st.dataframe(regime_result["details"], width="stretch", hide_index=True)
            st.download_button(
                "Export regime research CSV", regime_result["details"].to_csv(index=False),
                file_name=f"{regime_symbol}_regime_history.csv", mime="text/csv",
            )
            st.caption(
                "Forward returns are descriptive outcomes conditioned on the regime observed at each event. "
                "This is not a strategy backtest. Regime thresholds are fixed heuristics, not learned probabilities; "
                "overlapping observations are not independent."
            )

st.subheader("Historical anomaly validation")
st.caption(
    "Descriptive, out-of-sample event review using only prices recorded after each alert timestamp. "
    "Forward returns are measured from the last closed 1h candle at or before the event; "
    "this is an evaluation view, not a forecast or a definition of a false positive."
)
validation_events = store.anomaly_events(limit=1000, active_only=False)
validation_symbols = sorted(set(validation_events["symbol"])) if not validation_events.empty else []
validation_candles = {symbol: store.candles(symbol, "1h", 1000) for symbol in validation_symbols}
validation = evaluate_anomaly_history(validation_events, validation_candles)
if validation["details"].empty:
    st.info("No persisted anomaly events are available yet. The validation sample will grow as the collector records alerts.")
else:
    details = validation["details"]
    v1, v2, v3, v4 = st.columns(4)
    v1.metric("Recorded events", len(details))
    v2.metric("Events with 1h outcome", int(details["forward_1h_pct"].notna().sum()))
    v3.metric("Events with 4h outcome", int(details["forward_4h_pct"].notna().sum()))
    v4.metric("Events with 24h outcome", int(details["forward_24h_pct"].notna().sum()))
    if validation["summary"].empty:
        st.info("Forward outcomes are not yet available; allow more 1h candles to accumulate after alert timestamps.")
    else:
        st.markdown("**Forward price movement by alert level**")
        st.dataframe(validation["summary"], width="stretch", hide_index=True)
    if not validation["components"].empty:
        st.markdown("**Evidence frequency across recorded alerts**")
        st.dataframe(validation["components"], width="stretch", hide_index=True)
    st.markdown("**Event-level review**")
    detail_view = details[[
        "symbol", "source_time", "level", "score", "components_text",
        "observed_duration_minutes", "forward_1h_pct", "forward_4h_pct", "forward_24h_pct"
    ]].copy()
    detail_view.columns = [
        "Symbol", "Alert time (UTC)", "Level", "Score", "Evidence",
        "Observed persistence (min)", "1h return %", "4h return %", "24h return %"
    ]
    st.dataframe(detail_view, width="stretch", hide_index=True)
    st.caption(
        "Positive/negative return shares are descriptive only. A move against the alert is not automatically a false positive; "
        "an anomaly alert identifies unusual conditions, not a directional prediction. Outcomes missing future candles are excluded per horizon."
    )


st.subheader("Stage 3.5 — adaptive statistical intelligence")
st.caption(
    "Per-symbol volume thresholds are estimated from prior closed-candle volume ratios. "
    "The current observation is excluded from its own quantile and median/MAD baseline; "
    "symbols without enough history remain insufficient rather than receiving a forced label."
)
adaptive_columns = [
    "Symbol", "Adaptive volume state", "Adaptive volume x baseline",
    "Adaptive spike threshold", "Adaptive volume robust z", "Adaptive baseline n",
]
if not scan_frame.empty:
    adaptive_view = scan_frame[adaptive_columns].copy()
    adaptive_view = adaptive_view.sort_values(
        ["Adaptive volume state", "Adaptive volume robust z"],
        ascending=[True, False], na_position="last",
    )
    st.dataframe(adaptive_view, width="stretch", hide_index=True)
    st.caption(
        "Quantile thresholds are asset-specific empirical reference levels, not calibrated probabilities. "
        "Robust z-scores use median absolute deviation; a zero-MAD baseline is handled explicitly."
    )

st.subheader("Stage 3 — advanced market intelligence")
st.caption(
    "Volatility clustering, benchmark-relative divergence and market-wide stress breadth. "
    "All relationship comparisons use aligned closed 1h returns; outputs describe unusual conditions, not future direction."
)
stress = summarize_market_stress(anomaly_by_symbol, volatility_clusters)
s1, s2, s3, s4 = st.columns(4)
s1.metric("Market stress state", stress["state"])
s2.metric("Anomalous symbols", f'{stress["anomalous"]}/{stress["eligible"]}' if stress["eligible"] else "—")
s3.metric("Elevated severity", stress["high_severity"])
s4.metric("Volatility expanding", stress["volatility_expanding"])
if stress["affected_symbols"]:
    st.write("Affected symbols: " + ", ".join(stress["affected_symbols"]))
cluster_rows = []
for cluster_symbol, cluster in volatility_clusters.items():
    cluster_rows.append({
        "Symbol": cluster_symbol,
        "Volatility state": cluster["state"],
        "Short volatility %": cluster["short_volatility_pct"],
        "Baseline volatility %": cluster["baseline_volatility_pct"],
        "Volatility ratio": cluster["volatility_ratio"],
        "Historical percentile": cluster["historical_percentile"],
        "EWMA volatility %": cluster["ewma_volatility_pct"],
        "Abs-return autocorrelation": cluster["absolute_return_autocorrelation"],
        "Baseline observations": cluster["observations"],
    })
cluster_frame = pd.DataFrame(cluster_rows)
if not cluster_frame.empty:
    st.markdown("**Volatility clustering and regime pressure**")
    st.dataframe(cluster_frame, width="stretch", hide_index=True)
else:
    st.info("Volatility clustering requires a longer history of closed hourly candles.")
relationships = analyze_cross_asset_relationships(
    scan_1h, benchmark="BTCUSDT", lookback=24, baseline_window=120, min_observations=30
)
if relationships.empty:
    st.info("Cross-asset divergence needs BTCUSDT plus sufficient common hourly history.")
else:
    st.markdown("**Cross-asset divergence versus BTCUSDT**")
    st.dataframe(relationships, width="stretch", hide_index=True)
    unusual = relationships[relationships["Relationship state"].isin(["DIVERGING", "CORRELATION_BREAK"])]
    if not unusual.empty:
        st.warning(
            "Unusual benchmark relationships detected: "
            + ", ".join(unusual["Symbol"].astype(str).tolist())
            + ". Review the relative-move and correlation evidence above."
        )
st.caption(
    "Volatility ratios compare recent short-window realized volatility with the longer baseline. "
    "EWMA uses a 0.94 decay factor. Divergence z-scores use a robust median/MAD reference distribution. "
    "These are descriptive statistical diagnostics, not calibrated probabilities."
)

st.subheader("Market breadth")
st.caption(
    "Share of eligible tracked symbols classified as trending up, trending down, or ranging by the 1h ADX regime. "
    "Symbols without enough closed candles are excluded from percentages."
)
breadth = summarize_market_breadth(scan_1h)
breadth_counts = breadth["counts"]
breadth_cols = st.columns(4)
for column, label, key in zip(
    breadth_cols,
    ("Trending up", "Trending down", "Ranging", "Insufficient data"),
    ("TRENDING_UP", "TRENDING_DOWN", "RANGING", "INSUFFICIENT_DATA"),
):
    pct = breadth["percentages"].get(key)
    column.metric(label, breadth_counts[key],
                  f"{pct:.1f}% of eligible" if pct is not None else "No eligible data")
st.caption(
    f"{breadth['symbols_eligible']} of {breadth['symbols_total']} tracked symbols have sufficient regime data. "
    "Breadth is a descriptive snapshot, not a directional forecast."
)

st.subheader("Cross-coin correlation")
st.caption(
    "Pearson correlation of aligned 1h percentage returns over up to the latest 100 closed candles. "
    "Only common timestamps are compared; cells remain blank when fewer than 30 paired returns are available."
)
correlations = calculate_correlation_matrix(scan_1h, lookback=100, min_observations=30)
if correlations.empty or correlations.dropna(how="all").empty:
    st.info("Correlation data is still collecting; at least 30 aligned hourly returns are required.")
else:
    correlation_fig = go.Figure(go.Heatmap(
        z=correlations.to_numpy(),
        x=correlations.columns.tolist(),
        y=correlations.index.tolist(),
        zmin=-1, zmax=1, colorscale="RdBu",
        colorbar={"title": "Pearson r"},
        hovertemplate="%{y} vs %{x}<br>Correlation: %{z:.3f}<extra></extra>",
    ))
    correlation_fig.update_layout(
        height=max(420, min(900, 28 * len(correlations) + 180)),
        template="plotly_dark", xaxis_title="Symbol", yaxis_title="Symbol",
    )
    st.plotly_chart(correlation_fig, width="stretch")
    st.caption("Correlation describes historical co-movement; it does not establish causation or guarantee future relationships.")

st.subheader("Multi-timeframe trend alignment")
st.caption(
    "EMA 20/50/200 alignment and EMA slope define trend; RSI and MACD histogram describe momentum; "
    "ATR as a percentage of price describes relative volatility. All calculations use closed candles."
)
alignment_rows = []
for symbol in symbols:
    frames = {timeframe: store.candles(symbol, timeframe, 500)
              for timeframe in ("5m", "15m", "1h", "4h")}
    report = analyze_multi_timeframe(frames)
    row = {"Symbol": symbol, "Alignment": report["alignment"],
           "Composite score": report["composite_score"]}
    for timeframe, result in report["timeframes"].items():
        row[f"{timeframe} trend"] = result["trend"]
        row[f"{timeframe} momentum"] = result["momentum"]
        row[f"{timeframe} volatility"] = result["volatility"]
    alignment_rows.append(row)
if alignment_rows:
    st.dataframe(pd.DataFrame(alignment_rows), width="stretch", hide_index=True)

st.subheader("Historical futures context")
st.caption(
    "Funding history is shown as the reported rate per settlement. Hourly open-interest statistics "
    "are exchange-provided aggregates; Binance currently exposes only the most recent month."
)
for symbol in symbols:
    funding = store.funding_history(symbol, limit=500)
    oi_history = store.open_interest_history(symbol, period="1h", limit=500)
    with st.expander(f"{symbol} — historical funding and open interest", expanded=False):
        left, right = st.columns(2)
        with left:
            st.markdown("**Funding rate history**")
            if funding.empty:
                st.info("No funding history stored yet. Run the collector to populate it.")
            else:
                funding_chart = funding.set_index("funding_time")[["funding_rate"]]
                st.line_chart(funding_chart, width="stretch")
                st.caption(f"{len(funding)} observations stored")
        with right:
            st.markdown("**Hourly open-interest value (quote currency)**")
            if oi_history.empty:
                st.info("No hourly open-interest history stored yet. Run the collector to populate it.")
            else:
                if oi_history["sum_open_interest_value"].notna().any():
                    oi_column = "sum_open_interest_value"
                    oi_label = "Open-interest value"
                else:
                    oi_column = "sum_open_interest"
                    oi_label = "Open-interest quantity"
                oi_chart = oi_history.set_index("timestamp")[[oi_column]].rename(
                    columns={oi_column: oi_label}
                )
                st.line_chart(oi_chart, width="stretch")
                st.caption(f"{len(oi_history)} hourly observations stored")

st.subheader("Technical analysis")
st.caption(
    "Indicators are mathematical summaries of historical candles, not forecasts or trading signals. "
    "The currently forming candle is excluded from calculations."
)

for symbol in symbols:
    candles = store.candles(symbol, tf, 500)
    with st.expander(f"{symbol} / {tf}", expanded=(symbol == symbols[0])):
        if candles.empty:
            st.warning("No candles in local database. Run the collector once from terminal.")
            continue

        candles["close_time"] = pd.to_datetime(candles["close_time"], utc=True, errors="coerce")
        now = pd.Timestamp.now(tz="UTC")
        closed = candles.loc[candles["close_time"] <= now].copy()
        if closed.empty:
            st.warning("No fully closed candles are available yet.")
            continue

        data = add_market_structure(add_indicators(closed))
        st.markdown("**Swing-anchored Fibonacci map**")
        fib = calculate_fibonacci_levels(data)
        if fib["state"] != "READY":
            st.info("Fibonacci levels need two confirmed alternating swing pivots in the selected timeframe.")
        else:
            st.caption(
                f'{fib["direction"]} impulse • swing low {fib["swing_low"]:,.6g} • '
                f'swing high {fib["swing_high"]:,.6g} • range {fib["swing_size_pct"]:.2f}%'
            )
            fib_rows = [
                {"Level type": item["type"], "Ratio": f'{item["ratio"]:.1%}', "Price": item["price"]}
                for item in fib["levels"]
            ]
            st.dataframe(pd.DataFrame(fib_rows), width="stretch", hide_index=True)
        st.markdown("**Auction structure: VWAP, volume profile and price zones**")
        vwap = calculate_rolling_vwap(data, window=100)
        profile = calculate_volume_profile(data, bins=30)
        zones = identify_price_zones(data)
        a1, a2, a3 = st.columns(3)
        a1.metric("Rolling VWAP (100 bars)", "—" if vwap["vwap"] is None else f'{vwap["vwap"]:,.6g}',
                  "Insufficient / zero volume" if vwap["distance_pct"] is None else f'{vwap["distance_pct"]:+.2f}% vs close')
        a2.metric("Volume POC (approx.)", "—" if profile["poc"] is None else f'{profile["poc"]:,.6g}')
        a3.metric("70% value area", "—" if profile["value_area_low"] is None else
                  f'{profile["value_area_low"]:,.6g} – {profile["value_area_high"]:,.6g}')
        if zones["zones"]:
            zone_rows = [{
                "Zone": item["type"], "Lower": item["low"], "Upper": item["high"],
                "Midpoint": item["mid"], "Pivot touches": item["touches"],
                "Distance from close (%)": item["distance_pct"],
                "Repeated-level pool": item["liquidity_pool"],
            } for item in zones["zones"]]
            st.dataframe(pd.DataFrame(zone_rows), width="stretch", hide_index=True)
        else:
            st.info("No repeated confirmed swing-price clusters meet the current tolerance.")
        st.caption("Volume profile allocates each candle's volume to its typical-price bin (an OHLCV approximation, not tick-level volume-at-price). VWAP is rolling over the latest 100 closed bars. Zones use confirmed pivots; repeated levels are observed liquidity pools, not guaranteed targets.")
        st.markdown("**Candlestick pattern observations**")
        patterns = detect_candlestick_patterns(data, lookback=8)
        if patterns.empty:
            st.info("No rule-defined patterns detected in the recent closed candles.")
        else:
            pattern_view = patterns.copy()
            pattern_view["open_time"] = pd.to_datetime(pattern_view["open_time"], utc=True, errors="coerce")
            pattern_view.columns = ["Candle time (UTC)", "Pattern", "Geometric definition", "Context"]
            st.dataframe(pattern_view, width="stretch", hide_index=True)
        latest = data.iloc[-1]
        latest = data.iloc[-1]
        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Close", f"{latest['close']:,.4f}")
        m2.metric("RSI (14)", "—" if pd.isna(latest["rsi_14"]) else f"{latest['rsi_14']:.2f}")
        m3.metric("ATR (14)", "—" if pd.isna(latest["atr_14"]) else f"{latest['atr_14']:,.4f}")
        m4.metric("EMA 20", "—" if pd.isna(latest["ema_20"]) else f"{latest['ema_20']:,.4f}")
        recent_events = data.loc[data["structure_event"].notna(), "structure_event"]
        m5.metric("Latest structure", recent_events.iloc[-1] if not recent_events.empty else "No break")

        fig = make_subplots(
            rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.035,
            row_heights=[0.60, 0.18, 0.22],
            subplot_titles=("Price, EMA and Bollinger Bands", "RSI (14)", "MACD (12, 26, 9)")
        )
        if vwap["vwap"] is not None:
            # Display the current rolling VWAP as a horizontal price reference.
            fig.add_hline(y=vwap["vwap"], line_dash="dash", line_width=1,
                          annotation_text="Rolling VWAP", row=1, col=1)
        if profile["poc"] is not None:
            fig.add_hline(y=profile["poc"], line_dash="dot", line_width=1,
                          annotation_text="Volume POC", row=1, col=1)
        for zone in zones["zones"][:8]:
            fig.add_hrect(y0=zone["low"], y1=zone["high"], opacity=0.10,
                          line_width=0, annotation_text=f'{zone["type"]} ({zone["touches"]})',
                          row=1, col=1)
        fig.add_trace(go.Candlestick(
            x=data.open_time, open=data.open, high=data.high, low=data.low,
            close=data.close, name="Price"
        ), row=1, col=1)
        for column, label in (
            ("ema_20", "EMA 20"), ("ema_50", "EMA 50"), ("ema_200", "EMA 200"),
            ("bb_upper", "BB Upper"), ("bb_mid", "BB Mid"), ("bb_lower", "BB Lower")
        ):
            fig.add_trace(go.Scatter(
                x=data.open_time, y=data[column], name=label, mode="lines",
                line={"width": 1}
            ), row=1, col=1)
        fig.add_trace(go.Scatter(
            x=data.open_time, y=data["swing_high"], name="Confirmed swing high",
            mode="markers", marker={"symbol": "triangle-down", "size": 9}
        ), row=1, col=1)
        fig.add_trace(go.Scatter(
            x=data.open_time, y=data["swing_low"], name="Confirmed swing low",
            mode="markers", marker={"symbol": "triangle-up", "size": 9}
        ), row=1, col=1)
        event_rows = data[data["structure_event"].notna()]
        if not event_rows.empty:
            fig.add_trace(go.Scatter(
                x=event_rows.open_time, y=event_rows.close,
                text=event_rows.structure_event, name="Structure break",
                mode="markers+text", textposition="top center",
                marker={"symbol": "diamond", "size": 9}
            ), row=1, col=1)

        fig.add_trace(go.Scatter(
            x=data.open_time, y=data["rsi_14"], name="RSI 14", mode="lines"
        ), row=2, col=1)
        fig.add_hline(y=70, line_dash="dot", line_width=1, row=2, col=1)
        fig.add_hline(y=30, line_dash="dot", line_width=1, row=2, col=1)

        hist_colors = ["#26a69a" if value >= 0 else "#ef5350" for value in data["macd_hist"].fillna(0)]
        fig.add_trace(go.Bar(
            x=data.open_time, y=data["macd_hist"], name="MACD Histogram",
            marker_color=hist_colors
        ), row=3, col=1)
        fig.add_trace(go.Scatter(
            x=data.open_time, y=data["macd"], name="MACD", mode="lines"
        ), row=3, col=1)
        fig.add_trace(go.Scatter(
            x=data.open_time, y=data["macd_signal"], name="Signal", mode="lines"
        ), row=3, col=1)
        fig.update_layout(
            height=850, template="plotly_dark", xaxis_rangeslider_visible=False,
            hovermode="x unified", legend={"orientation": "h", "y": 1.03}
        )
        fig.update_yaxes(title_text="Price", row=1, col=1)
        fig.update_yaxes(title_text="RSI", range=[0, 100], row=2, col=1)
        fig.update_yaxes(title_text="MACD", row=3, col=1)
        st.plotly_chart(fig, width="stretch")

        st.download_button(
            f"Export {symbol} {tf} analysis CSV", data.to_csv(index=False),
            file_name=f"{symbol}_{tf}_indicators.csv", mime="text/csv"
        )


with st.expander("Stage 7 — chronological confluence research lab", expanded=False):
    st.caption(
        "Historical evidence is reconstructed from candles closed at each event timestamp. "
        "Future candles are used only for outcome measurement; missing outcomes are never filled."
    )
    research_symbol = st.selectbox("Research symbol", symbols, key="vxnqr_research_symbol")
    research_step = st.selectbox("Sampling interval (1h candles)", [1, 2, 4, 6, 12], index=2)
    research_cost = st.number_input("Assumed round-trip research cost (basis points)", min_value=0.0,
                                    max_value=100.0, value=10.0, step=1.0)
    if st.button("Run chronological evaluation", key="vxnqr_run_research"):
        with st.spinner("Reconstructing historical evidence without look-ahead..."):
            research_result = evaluate_confluence_history(
                research_symbol,
                store.candles(research_symbol, "1h", 1000),
                store.candles(research_symbol, "4h", 1000),
                step=int(research_step), max_events=100,
                round_trip_cost_bps=float(research_cost),
            )
        if research_result["insufficient_history"]:
            st.warning("Insufficient history: at least 205 closed 1h and 4h candles are required.")
        elif research_result["details"].empty:
            st.info("No eligible historical event timestamps were found.")
        else:
            st.metric("Historical observations evaluated", research_result["signals_evaluated"])
            st.dataframe(research_result["summary"], width="stretch", hide_index=True)
            st.markdown("**Event-level research ledger**")
            st.dataframe(research_result["details"], width="stretch", hide_index=True)
            st.download_button(
                "Export research ledger CSV",
                research_result["details"].to_csv(index=False),
                file_name=f"{research_symbol}_confluence_walk_forward.csv",
                mime="text/csv",
            )
            st.caption(
                "Directional return = observed forward return multiplied by the historical confluence direction. "
                "Net return subtracts the user-entered round-trip cost assumption. This is a fixed-rule historical "
                "diagnostic, not a fitted strategy, execution simulation, or evidence of future performance."
            )

st.caption(f"Local DB: {SETTINGS.db_path} • UTC: {datetime.now(timezone.utc).isoformat()}")
