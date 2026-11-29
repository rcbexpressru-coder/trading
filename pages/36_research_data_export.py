import streamlit as st
from vxnqr.config import SETTINGS
from vxnqr.storage import MarketStore
from vxnqr.dataset_export import build_dataset_archive

st.set_page_config(page_title="VXNQR — Research Data Export", page_icon="📦", layout="wide")
st.title("VXNQR :: Portable Research Data Export")
st.caption("Stage 36 • checksummed OHLCV dataset packages for independent research and reproducibility")
store = MarketStore(SETTINGS.db_path)
symbols = sorted(set(SETTINGS.symbols))
selected_symbols = st.multiselect("Assets", symbols, default=symbols)
timeframes = st.multiselect("Timeframes", ["1m", "5m", "15m", "1h", "4h"], default=["5m", "1h", "4h"])
limit = st.number_input("Maximum candles per asset/timeframe", min_value=100, max_value=20000, value=5000, step=100)
if st.button("Build research dataset package", type="primary"):
    try:
        frames = {}
        for symbol in selected_symbols:
            for timeframe in timeframes:
                frame = store.candles(symbol, timeframe, int(limit))
                if not frame.empty:
                    frames[f"{symbol}_{timeframe}"] = frame
        archive = build_dataset_archive(frames)
        st.session_state["vxnqr_research_archive"] = archive
        st.success(f"Prepared {len(frames)} datasets.")
    except ValueError as exc:
        st.error(str(exc))
if "vxnqr_research_archive" in st.session_state:
    st.download_button("Download checksummed research ZIP", st.session_state["vxnqr_research_archive"],
                       file_name="vxnqr_research_ohlcv.zip", mime="application/zip")
st.caption("Exports are read-only public OHLCV records. The archive is portable CSV, not a native Freqtrade data folder; it contains no trading signals or account data.")
