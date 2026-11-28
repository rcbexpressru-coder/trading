# VXNQR Crypto Intelligence Engine — Stage 2

Read-only local public-market-data collector and descriptive analytics dashboard for Binance USDⓈ-M futures.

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

No API key is used. Public endpoints include `/fapi/v1/klines`, `/fapi/v1/premiumIndex`, `/fapi/v1/depth`, `/fapi/v1/openInterest`, `/fapi/v1/fundingRate`, and `/futures/data/openInterestHist`.
Official docs: https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api

Latest candles can be incomplete; REST depth is a snapshot, not a synchronized order book. API availability and rate limits are controlled by the exchange.


## Stage 2 analytics

The dashboard currently calculates and displays:
- EMA 20, 50, and 200
- RSI 14 using Wilder smoothing
- MACD (12, 26, 9)
- Bollinger Bands (20, 2 standard deviations)
- ATR 14 using Wilder smoothing
- Confirmed swing highs/lows, HH/HL/LH/LL labels, and close-based BOS/CHoCH annotations
- Latest funding rate, open-interest snapshot, mark/index prices, mark-index basis, and top-of-book spread snapshot
- Historical funding-rate observations and hourly open-interest quantity/value charts, stored locally with duplicate-safe upserts

Only fully closed candles are used for chart calculations. Swing points are shown only after their right-side confirmation bars have elapsed. Existing SQLite databases are migrated automatically to add the open-interest and basis snapshot fields and the historical-data tables. Funding history is fetched from the public funding-rate endpoint; hourly open-interest statistics are limited by Binance to the most recent month. The collector refreshes recent records and upserts them into SQLite.

These values are descriptive historical/current market observations. They are not forecasts, trading recommendations, or instructions.

## Tests

Run the local unit tests:
```powershell
python -m pytest -q
python -m compileall -q app.py vxnqr tests
```

GitHub Actions runs the same tests and compile check on pushes to the Stage 2 branch.
