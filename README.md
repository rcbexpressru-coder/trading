# VXNQR Crypto Intelligence Engine — Stage 1

Read-only local public-market-data collector and dashboard for USDⓈ-M futures.

## Bangladesh compliance boundary
Bangladesh Bank FEPD-2 Circular No. 09 (29 October 2026) reiterates restrictions on virtual assets and activities facilitating their exchange, transfer, or trading. This project is restricted to public-data ingestion and general visualization. Do not use it to facilitate, recommend, arrange, simulate, or execute crypto trades from Bangladesh unless qualified local counsel confirms the intended use is lawful. Not legal advice.

Official circular: https://www.bb.org.bd/mediaroom/circulars/fepd-2/oct292026fepd-209e.pdf

## Install (Windows PowerShell; Python 3.11/3.12)
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

## Run
Dashboard:
```powershell
streamlit run app.py
```
One data collection cycle:
```powershell
python -m vxnqr.collector --symbols BTCUSDT ETHUSDT --timeframes 1m 5m 15m 1h 4h
```
Continuous local collection:
```powershell
python -m vxnqr.collector --loop
```

No API key is used. Endpoints: `/fapi/v1/klines`, `/fapi/v1/premiumIndex`, `/fapi/v1/depth`.
Official docs: https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api

Latest candles can be incomplete; REST depth is a snapshot, not a synchronized order book. API availability and rate limits are controlled by the exchange.
