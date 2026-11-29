# VXNQR Crypto Intelligence Engine — Stage 3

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
One data collection cycle for the configured automatic universe:
```powershell
python -m vxnqr.collector
```
One data collection cycle for specific symbols:
```powershell
python -m vxnqr.collector --symbols BTCUSDT ETHUSDT SOLUSDT --timeframes 1m 5m 15m 1h 4h
```
Continuous local collection (automatically refreshes the universe):
```powershell
python -m vxnqr.collector --loop
```

## Multi-coin universe

The collector discovers active Binance USDⓈ-M **USDT perpetual** contracts from public exchange metadata and 24-hour ticker statistics. It retains the configured core symbols (BTCUSDT and ETHUSDT by default), then adds the most liquid eligible contracts up to the configured universe size. Stablecoin bases and common leveraged-token suffixes are excluded. This is a liquidity-based discovery list, not a promise that a coin is safe, profitable, or suitable.

Configure these values in `.env`:
- `VXNQR_SYMBOLS`: core symbols always retained in the universe.
- `VXNQR_MAX_SYMBOLS`: maximum number of symbols collected and shown (default 20; maximum 100).
- `VXNQR_MIN_QUOTE_VOLUME`: minimum 24-hour quote volume in USDT for additional discovered symbols (default 10,000,000).
- `VXNQR_TIMEFRAMES`: collection timeframes (default 1m, 5m, 15m, 1h, 4h).
- `VXNQR_POLL_SECONDS`: delay after each complete collection cycle (default 60 seconds).
- `VXNQR_HISTORY_REFRESH_SECONDS`: refresh slower funding/open-interest history every 30 minutes by default (minimum 5 minutes).

The dashboard provides a market-wide scanner using stored 1h/4h data. Select symbols in the sidebar to inspect individual charts and multi-timeframe detail. Newly discovered symbols may show “Collecting / insufficient” until enough closed candles have been stored.

## Public data and safety

No API key is used. Public endpoints include `/fapi/v1/exchangeInfo`, `/fapi/v1/ticker/24hr`, `/fapi/v1/klines`, `/fapi/v1/premiumIndex`, `/fapi/v1/depth`, `/fapi/v1/openInterest`, `/fapi/v1/fundingRate`, and `/futures/data/openInterestHist`.
Official docs: https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api

Latest candles can be incomplete; REST depth is a snapshot, not a synchronized order book. Liquidity metrics use only the best bid/ask levels returned by the public depth snapshot, not the full executable order book; displayed notional can change or disappear and is not a fill guarantee. Spread labels are simple descriptive thresholds (tight below 5 bps, moderate 5–20 bps, wide at or above 20 bps). Volatility labels rank ATR/close against the same symbol's recent closed-candle history; regime labels use ADX (25 threshold) and that volatility percentile. API availability and rate limits are controlled by the exchange. The collector uses public endpoints only and contains no account, order, or execution methods.

## Stage 2 analytics

The dashboard calculates and displays:
- EMA 20, 50, and 200
- RSI 14 using Wilder smoothing
- MACD (12, 26, 9)
- Bollinger Bands (20, 2 standard deviations)
- ATR 14 using Wilder smoothing
- Confirmed swing highs/lows, HH/HL/LH/LL labels, and close-based BOS/CHoCH annotations
- Multi-timeframe trend state from EMA alignment/slope, momentum from RSI/MACD, and relative volatility from ATR/price
- Cross-timeframe alignment (bullish, bearish, neutral, mixed, or insufficient data)
- Market-wide scanner with 24h relative-strength ranking, unusual 1h volume detection against the previous 20 closed candles, ATR/price volatility percentile against each coin's own history, ADX-based trending/ranging regime context, quoted bid/ask spread and top-of-book notional, plus price/open-interest/funding observations
- Market breadth counts and percentages for trending-up, trending-down, and ranging symbols, with insufficient-data coverage shown separately
- Cross-coin Pearson correlation heatmap using aligned 1h percentage returns from up to 100 fully closed candles; pairwise correlations require at least 30 common observations
- Latest funding rate, open-interest snapshot, mark/index prices, mark-index basis, and top-of-book spread snapshot
- Historical funding-rate observations and hourly open-interest quantity/value charts, stored locally with duplicate-safe upserts

Only fully closed candles are used for indicator and trend calculations. A timeframe with fewer than 205 usable candles is marked insufficient rather than assigned a misleading trend. Scores are descriptive summaries of indicator agreement; they are not probabilities, forecasts, trading recommendations, or instructions.

Funding history is fetched from the public funding-rate endpoint; hourly open-interest statistics are limited by Binance to the most recent month. The collector refreshes recent records and upserts them into SQLite. Historical funding/open-interest endpoints are polled on a slower configurable cadence (30 minutes by default), while candle and current snapshot collection continues each cycle.

## Tests

Run the local unit tests:
```powershell
python -m pytest -q
python -m compileall -q app.py vxnqr tests
```

GitHub Actions runs the same test, dependency-consistency, and compile checks on pushes to `main` and pull requests targeting `main`.


### Explainable anomaly monitor

The scanner combines unusual 1h volume (up to 30 points), high volatility percentile (25), quoted-spread/liquidity stress (up to 20), funding-rate deviation (up to 20), and large 24h open-interest change (up to 15). Component points are capped at 100. At least two of the four primary inputs (volume, volatility, liquidity, funding) must be available before an alert level is assigned. Every non-zero component includes its evidence. Scores are heuristic attention markers, not probabilities, forecasts, trading signals, or recommendations.


### Complete anomaly detection and event history

The scanner evaluates five evidence families: unusual 1h volume versus the previous 20 closed candles; ATR/close volatility percentile versus the same symbol's recent history; latest funding settlement versus the previous 20 settlement observations using median and median absolute deviation (MAD); hourly open-interest change; and best quoted bid/ask spread plus top-of-book snapshot quality. Spread widening and top-of-book notional thinning are also compared with the same symbol's prior snapshots once at least ten baseline observations are available. Funding thresholds use minimum absolute-change floors of 0.5 bps for elevated and 1.0 bps for spike classification.

The composite score is a capped heuristic from 0 to 100. Component points and plain-language evidence are shown for each contribution. At least two of the four primary inputs (volume, volatility, liquidity, funding) must be available before an alert level is assigned. Open interest is supplemental evidence. Alert events are persisted in SQLite by symbol and source-candle timestamp, with first/last observed times and active/resolved state. Historical events remain available after resolution. Scores are not calibrated probabilities, forecasts, or trading recommendations; thresholds require prospective and out-of-sample validation.


### Historical anomaly validation

The dashboard reviews up to 1,000 persisted anomaly events against stored 1h candles. For each event, it anchors the reference price to the last closed hourly candle at or before the event timestamp, then measures the first available close at or after +1h, +4h, and +24h. It reports event counts, median forward return, mean absolute move, positive/negative return shares, evidence-component frequency, and observed alert persistence. Events without a future candle are excluded from that horizon rather than filled or estimated.

This is an observational review, not a labeled classifier test: an anomaly is not inherently bullish or bearish, and a move against the market context is not automatically a false positive. The historical event sample only grows while the collector is running and recording alerts. Reliable conclusions require a sufficiently large, varied, out-of-sample sample across market regimes.


## Stage 3 advanced intelligence

The Stage 3 dashboard adds three read-only statistical views over stored 1h closed candles:

- **Volatility clustering:** short-window realized volatility versus a longer baseline, historical percentile excluding the current observation, EWMA volatility (decay 0.94), and lag-1 autocorrelation of absolute returns. States distinguish stable, expanding, extreme clustering and compression. The view requires sufficient history and does not annualize or forecast volatility.
- **Cross-asset relationships:** aligns common timestamps and compares each tracked asset with BTCUSDT over a recent 24-hour return window. It reports benchmark-relative cumulative movement, robust median/MAD divergence z-score, and recent versus prior Pearson correlation. DIVERGING and CORRELATION_BREAK are descriptive relationship changes, not directional signals.
- **Market stress breadth:** summarizes the proportion of eligible tracked symbols with anomaly alerts, elevated-severity events and expanding volatility. It distinguishes localized, elevated and broad-market stress and reports affected symbols.

The advanced panel requires BTCUSDT and adequate aligned hourly history for cross-asset comparisons. Missing or insufficient data is shown as unavailable rather than imputed. The stress labels are transparent heuristic thresholds, not calibrated probabilities. All outputs are descriptive; no exchange authentication, private account access, order placement, or trade execution is included.


## Stage 3.5 adaptive statistical intelligence

The scanner now includes an asset-specific adaptive volume diagnostic. For each symbol, it computes each closed candle's volume as a multiple of the median volume over the preceding 20 candles, then compares the latest multiple with up to 120 prior multiples. The current observation is excluded from its own reference distribution. The dashboard reports the empirical 80th-percentile elevated threshold, 95th-percentile spike threshold, historical median/MAD, robust z-score and baseline observation count.

At least 30 prior ratio observations are required. Incomplete candles, zero/invalid reference medians, and insufficient histories are not silently imputed. A zero-MAD baseline is handled explicitly. The labels NORMAL, ELEVATED and SPIKE describe relative volume unusualness for that asset; they are not probabilities, forecasts or trade instructions.

This is the first adaptive baseline module. Further adaptive thresholds should be added only with explicit timestamp alignment, no-lookahead tests, sparse-history handling and out-of-sample evaluation. Chronological walk-forward evaluation is preferred over randomly shuffled time-series splits; backtest selection and look-ahead bias remain material risks.


## Stage 4 price-action research primitives

The technical-analysis view now includes two rule-based descriptive modules:

- **Fibonacci map:** uses the latest two confirmed alternating swing pivots produced by the existing delayed-pivot market-structure module. It reports 23.6%, 38.2%, 50%, 61.8%, and 78.6% retracements plus 127.2%, 161.8%, 200%, and 261.8% extensions. The impulse direction is determined by pivot order. Levels are unavailable until two valid pivots exist; no pivots are inferred from future bars.
- **Candlestick observations:** detects doji, hammer-shaped and shooting-star-shaped candles, bullish/bearish engulfing, inside bars, and simple morning/evening-star geometries. Each row includes the candle timestamp and a plain-language geometric definition. These labels do not establish trend context or predict subsequent direction.

Both modules exclude incomplete candles and validate OHLC geometry. Pattern interpretation is context-dependent; empirical performance must be assessed by asset, timeframe and regime before any claim of predictive usefulness.


## Stage 5 — auction and price-location intelligence

The technical-analysis view adds three explainable layers, all calculated from fully closed OHLCV candles:

- **Rolling VWAP (100 bars):** volume-weighted typical price across the latest 100 closed bars, plus the current close's percentage distance from it. This is a rolling window, not an exchange session VWAP.
- **Approximate volume profile:** each candle's reported volume is assigned to the price bin containing its typical price. The dashboard reports the point of control (POC) and a contiguous 70% value area grown from the highest-volume bin. Because Binance kline data does not include trade-by-trade volume-at-price, this is an OHLCV approximation, not a true footprint or exchange volume profile.
- **Swing reaction zones:** confirmed swing highs and lows are clustered by a configurable percentage tolerance. Repeated clusters are marked as observed equal-high/equal-low liquidity pools. These are historical price structures, not resting-order measurements or guaranteed future targets.

The chart overlays rolling VWAP, approximate POC, and the nearest confirmed support/resistance zones. No private order-book feed, account data, or execution functionality is used.


## Stage 6 — confluence and evidence engine

The market-wide scanner now reports a transparent confluence summary per symbol. The engine evaluates:

- 1h and 4h EMA structure (EMA 20/50/200) as trend context.
- 1h and 4h RSI/MACD histogram agreement as momentum context.
- The latest confirmed 1h structure break, or recent confirmed swing labels when no break is present.

Each component records its direction, weight and human-readable evidence. The dashboard reports a weighted directional balance, agreement among non-neutral evidence, and evidence coverage. Opposing observations are retained in a visible conflict ledger. Missing or incomplete timeframes do not receive fabricated neutral scores.

The directional balance and agreement percentage are descriptive summaries, not probabilities, forecasts, or trade instructions. This first version deliberately excludes non-directional anomaly, volume-spike, funding and open-interest observations from directional voting; those remain separate context layers so a volume spike cannot silently become a bullish or bearish vote. All source candles must be closed.


## Stage 7 — chronological research and walk-forward validation

The dashboard includes an on-demand research lab for the selected symbol. It reconstructs historical confluence observations from 1h and 4h candles using only rows whose candle `close_time` is at or before each historical event timestamp. At least 205 closed bars are required for each timeframe. Sampling interval and maximum event count are bounded to keep the analysis local and responsive.

For each historical observation, the engine records the confluence state, evidence balance, agreement, coverage and component weights. For bullish/bearish confluence only, it measures forward 1h, 4h and 24h price changes from the event candle close to the first available 1h close at or after the requested horizon. Directional return is the observed return multiplied by the historical evidence direction. An optional, explicit round-trip cost assumption (default 10 bps) is subtracted to show a simple net sensitivity; it is not a measured fee or slippage estimate.

The summary reports sample counts, missing outcomes, directional win share, mean/median directional return and mean net return by historical state and horizon. Missing future candles remain missing. Mixed/neutral observations remain in the event ledger but do not receive an artificial bullish/bearish return.

This is a fixed-rule chronological research diagnostic, not a fitted machine-learning model, full portfolio backtest, execution simulator or forecast. It does not model funding payments, intrabar path, position sizing, leverage, liquidation, market impact, actual fees, slippage or overlapping exposure. Repeated events are not independent observations; small samples and regime changes can make summary statistics unstable. Any future parameter tuning must use separate chronological training, validation and untouched test periods.


## Stage 8 — regime-aware market intelligence

The market scanner now adds a VXNQR regime label built from three transparent layers: ADX-based trend/range structure, volatility clustering relative to the asset's own history, and optional anomaly/broad-market stress context. Labels include TRENDING_UP, TRENDING_DOWN, RANGE_BOUND, HIGH_VOLATILITY, STRESSED, TRANSITION and INSUFFICIENT_DATA. Stress takes precedence only when severe anomaly/stress context is combined with volatility expansion; high volatility is kept distinct from directional trend. The dashboard shows the underlying inputs and universe regime breadth so the label is auditable.

The historical regime research panel reconstructs each regime from the 1h candles available at that event timestamp, then measures subsequent 1h, 4h and 24h returns. It reports sample counts, missing outcomes, median return, mean absolute move and positive-return share by regime. Future candles are used only for outcomes and never for historical classification. Missing outcomes remain missing.

Regime labels are heuristic context categories, not probabilities or predictions. The historical study is a descriptive conditional-return analysis, not a strategy backtest. Overlapping observations are not independent; thresholds are not optimized; and the study does not model fees, funding, slippage, leverage, liquidation, market impact or execution. Any future threshold calibration requires separate chronological training, validation and untouched test periods.


## Research governance, reproducibility and temporal integrity (Stages 27–36)

The later research modules add controls around the analytical lifecycle:

- **Stage 27 — Research governance:** register falsifiable hypotheses and preserve versioned human review decisions. Passing a gate only permits human review; it does not approve or activate a strategy.
- **Stage 28 — Portfolio risk:** historical aligned-return correlation, drawdown, VaR and expected-shortfall diagnostics using researcher-supplied weights.
- **Stage 29 — Snapshot vault:** immutable, idempotent closed-candle observations with schema version and SHA-256 payload digest.
- **Stage 30 — Evidence bundles:** bounded 1h/4h candles, quote snapshots, funding, open interest, observed force-order events, anomaly history and market context are preserved with per-section hashes and explicit coverage.
- **Stage 31 — Snapshot replay audit:** verify stored payload and section hashes, schema consistency and timestamps. This verifies evidence integrity; it does not recreate exchange state or rerun every intelligence model.
- **Stage 32 — Portfolio stress:** concentration HHI, effective position count, covariance-based component-risk contribution and user-defined hypothetical shocks. Stress cases have no assigned probabilities.
- **Stage 33 — Temporal integrity:** prefix-invariance checks compare indicator/structure values computed at a historical cutoff with values at that same cutoff after later candles are appended. This catches many future-leakage errors but is not a proof that every downstream model or data join is causal.
- **Stage 34 — Experiment registry:** bind a registered hypothesis to a pinned Git commit, strategy version, parameter manifest, cost assumptions and the exact Stage 30 snapshot digest set.
- **Stage 35 — Multi-resolution outcome audit:** compare 1h scenario outcomes with finer 5m OHLC paths; gaps remain unresolved and same-5m-bar collisions remain ambiguous.
- **Stage 36 — Portable research export:** package standard UTC OHLCV CSV files with a manifest and SHA-256 checksums. This is a portable research format, not a native Freqtrade data-directory archive.

- **Stage 37 — End-to-end research replay:** audit a fixed Stage 30 evidence set for payload/section digest integrity, schema and source-time consistency, capture-after-close ordering, duplicate keys and declared source coverage. Produce a deterministic replay identity and downloadable JSON manifest. A verified replay confirms stored evidence integrity, not market-data truth or completeness; it does not regenerate every derived indicator or reconstruct an exchange-atomic state.

### Freqtrade interoperability and design references

VXNQR borrows engineering principles from mature research/backtesting systems: fixed historical datasets, reproducible experiment artifacts, explicit cost assumptions, lower-timeframe detail checks, and look-ahead diagnostics. See the [Freqtrade project](https://github.com/freqtrade/freqtrade), its [backtesting documentation](https://www.freqtrade.io/en/stable/backtesting/), and [strategy customization documentation](https://www.freqtrade.io/en/stable/strategy-customization/). VXNQR does not import Freqtrade code or depend on its runtime.

All VXNQR modules remain public-data-only and read-only. The research weights and hypothetical shocks are not allocations or orders. No private account credentials, order placement, automated execution, or profit guarantees are part of this project. Data capture is prospective where noted; historical observations are not fabricated or backfilled.


## Stage 38 — Operational Intelligence

Stage 38 adds a bounded SQLite health ledger for the local public-data collector and a dedicated Streamlit observability page. It tracks the latest status, latency, last success, total successes/failures and consecutive failures for each service/source/symbol/timeframe key. The collector instruments public kline, quote/futures snapshot, funding history, open-interest history and universe-discovery requests; it also records intelligence-persistence outcomes, completed collection cycles, and public force-order WebSocket connection/message/reconnect observations.

The dashboard classifies source keys as HEALTHY, DEGRADED, STALE, CLOCK_SKEW or UNKNOWN using explicit conservative freshness thresholds. Future-dated observations are not treated as fresh. It shows last-observed age separately from last-success age and preserves failure counters without retaining raw exchange payloads, API credentials or private account information. Storage is an upsert keyed by source identity rather than an unbounded per-request log.

The thresholds are local diagnostics, not Binance service-level agreements. A successful HTTP request does not establish completeness or truth; a quiet sampled liquidation stream is not proof of disconnection; process telemetry cannot detect every host, clock or database failure. Start the collector to populate the page. Existing databases are migrated additively when the updated MarketStore initializes.

Stage 38 remains public-data-only and read-only. It does not restart services automatically, contact private endpoints, place orders, or make trading decisions.


## Stage 39 — Multi-Strategy Evidence Matrix

The research matrix evaluates five transparent rule hypotheses on the latest fully closed candles: EMA trend alignment, MACD momentum, RSI mean reversion, Bollinger-band reversion, and a close-based volume breakout. The breakout reference uses only the prior 20 bars and requires current volume of at least 1.5 times the prior median. At least 205 closed candles are required for EMA200 context.

Each hypothesis publishes its own BULLISH, BEARISH or NEUTRAL state, rationale and key inputs. The aggregate view reports directional balance, vote agreement, active-vote coverage and explicit disagreement. A consensus label requires at least two active hypotheses; one active hypothesis is LOW_COVERAGE, conflicting hypotheses remain visible, and no active votes produce NO_ACTIVE_VIEW. Directional balance is normalized against all five hypotheses; vote agreement is calculated only among active directional votes.

This is an explainable research comparison, not an optimized strategy ensemble or calibrated probability model. Contrarian RSI/Bollinger hypotheses can intentionally disagree with trend-following hypotheses. The module uses closed candles and a prior-bar volume reference; prefix-invariance tests ensure future appended candles do not alter a historical cutoff result. It does not simulate fees, funding, slippage, leverage, liquidation, portfolio exposure or execution, and it does not emit orders or recommendations.


## Stage 40 — System Readiness Console

A single local operator view now checks SQLite quick integrity, required schema tables, selected symbol/timeframe candle counts, latest closed-candle age, Stage 30 evidence-bundle count and Stage 38 collector health. Each symbol/timeframe is classified as MISSING, INSUFFICIENT_HISTORY, STALE or READY using explicit candle-count and freshness rules. The overall state distinguishes BLOCKED, NOT_READY, READY_WITH_WARNINGS and READY.

READY means the selected local research dataset meets these technical checks; it is not an exchange-availability guarantee, regulatory approval, trading authorization or evidence that a strategy is profitable. Stage 30 bundle counts are not a substitute for the Stage 37 digest/temporal replay audit. The page is local and read-only.

## Reliability and release acceptance

VXNQR readiness is deliberately conservative and is not a trading-authorization state.

### Stage 40 readiness states

- `READY`: every requested symbol/timeframe pair has at least 205 fully closed candles within its freshness limit, the SQLite quick check succeeds, and collector telemetry is healthy.
- `READY_WITH_WARNINGS`: candle coverage and freshness pass, but collector telemetry is degraded or unavailable.
- `NOT_READY`: one or more requested pairs are missing, stale, or below the required closed-candle history.
- `BLOCKED`: SQLite integrity check fails or a required storage table is missing.

Only requested, recognized timeframes are evaluated. An empty or invalid request is not evidence that the whole market-data system is ready. The report is local diagnostics, not an exchange SLA, legal opinion, forecast, recommendation, or permission to trade.

### Data-quality and clock semantics

- Quality coverage counts only candles with `close_time <= report_time`.
- Open/future candles and invalid close timestamps are reported separately, not silently counted as usable history.
- A future-dated source observation is labeled `CLOCK_SKEW`, not fresh.
- Collector telemetry with future observation or success timestamps is critical until the host clock and source timestamps are investigated.
- A missing feed is reported as `NO_DATA`; it is not imputed as healthy.
- SQLite `quick_check` is not a backup, restore, or disaster-recovery test.

### Immutable evidence semantics

- Stage 30 evidence is keyed by symbol, timeframe, and source candle close time.
- The first evidence capture for that key is immutable. A later collection for the same candle returns the digest of the stored record; it does not pretend that a changed auxiliary-data payload replaced it.
- Stage 37 replay validates stored payload and section digests, schema consistency, and capture-time constraints. It does not recreate exchange state or rerun every dashboard calculation.
- Malformed evidence must produce an explicit integrity finding rather than crash the audit.

### Release acceptance checklist

A release candidate is not complete until all applicable items are evidenced:

1. GitHub Actions passes on both Windows and Ubuntu using the same Python version, dependency installation, `pip check`, unit tests, and compile check.
2. The operator runs the same checks on the intended Windows installation.
3. The dashboard is opened locally and BTCUSDT/ETHUSDT charts plus Operational Intelligence, Strategy Evidence Matrix, System Readiness, and Stage 37 replay are inspected.
4. The collector runs long enough to generate fresh, timestamped observations; source freshness and missing-feed states are reviewed.
5. A local backup and restore procedure for the SQLite database is tested separately from `quick_check`.
6. Security review and production deployment configuration are completed before external distribution. VXNQR's technical readiness gates do not re-litigate an operator's separately obtained jurisdictional permissions.

CI success does not prove local Windows acceptance, exchange completeness, predictive performance, legal compliance, or production availability. Live trading, account authentication, and order execution remain disabled by design.



## Stage 41 — Verified SQLite recovery

The recovery module adds an online SQLite backup using the SQLite backup API, followed by `PRAGMA integrity_check`, SHA-256 identification, and same-directory atomic publication. A failed backup does not replace the previously published backup. Restore validates the backup before preparing a replacement, requires explicit `overwrite=True` when the destination exists, checks the restored database, and atomically publishes it only after validation. Restore refuses a target with `-wal` or `-shm` sidecars; stop all target database users before restoring.

Example:

```python
from vxnqr.recovery import create_verified_backup, restore_verified_backup

backup = create_verified_backup("data/vxnqr.db", "backups/vxnqr-verified.sqlite3")
print(backup["status"], backup["sha256"])

# Only after stopping all processes that use the target database:
restore = restore_verified_backup(
    "backups/vxnqr-verified.sqlite3",
    "data/vxnqr-restored.db",
)
print(restore["status"], restore["integrity_check"])
```

These functions provide local integrity-checked backup/restore primitives, not a complete disaster-recovery program. Operators must still test recovery on their actual Windows installation, retain independent/off-host copies, define retention and encryption, and rehearse restoration with the collector and dashboard stopped. No automated scheduler, remote upload, credential handling, or trading functionality is included. Stage 41 is covered by isolated SQLite tests on the Windows and Ubuntu CI matrix.
