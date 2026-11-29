import asyncio

from vxnqr.exchange import PublicFuturesClient
from vxnqr.storage import MarketStore


def test_funding_history_upserts_and_returns_time_order(tmp_path):
    store = MarketStore(tmp_path / "history.db")
    store.save_funding_rates([
        {
            "symbol": "BTCUSDT", "fundingTime": 1760000000000,
            "fundingRate": "0.0001", "markPrice": "100000", "rateType": "Regular",
        },
        {
            "symbol": "BTCUSDT", "fundingTime": 1760028800000,
            "fundingRate": "-0.0002", "markPrice": "101000", "rateType": "Regular",
        },
    ])
    # Replaying the same exchange records must not create duplicates.
    store.save_funding_rates([
        {
            "symbol": "BTCUSDT", "fundingTime": 1760000000000,
            "fundingRate": "0.0003", "markPrice": "100500", "rateType": "Regular",
        },
    ])
    history = store.funding_history("BTCUSDT")
    assert len(history) == 2
    assert history.iloc[0]["funding_rate"] == 0.0003
    assert history["funding_time"].is_monotonic_increasing


def test_open_interest_history_is_scoped_by_symbol_and_period(tmp_path):
    store = MarketStore(tmp_path / "history.db")
    records = [
        {
            "symbol": "ETHUSDT", "timestamp": 1760000000000,
            "sumOpenInterest": "5000", "sumOpenInterestValue": "15000000",
        },
        {
            "symbol": "ETHUSDT", "timestamp": 1760003600000,
            "sumOpenInterest": "5100", "sumOpenInterestValue": "15300000",
        },
    ]
    store.save_open_interest_history(records, period="1h")
    store.save_open_interest_history(records[:1], period="4h")
    hourly = store.open_interest_history("ETHUSDT", period="1h")
    four_hour = store.open_interest_history("ETHUSDT", period="4h")
    assert len(hourly) == 2
    assert len(four_hour) == 1
    assert hourly.iloc[-1]["sum_open_interest_value"] == 15300000
    assert hourly["timestamp"].is_monotonic_increasing


def test_empty_history_does_not_fail(tmp_path):
    store = MarketStore(tmp_path / "history.db")
    store.save_funding_rates([])
    store.save_open_interest_history([])
    assert store.funding_history("BTCUSDT").empty
    assert store.open_interest_history("BTCUSDT").empty


def test_exchange_history_methods_use_public_endpoints(monkeypatch):
    client = PublicFuturesClient("https://fapi.binance.com")
    calls = []

    async def fake_get(path, params=None):
        calls.append((path, params))
        return []

    monkeypatch.setattr(client, "get", fake_get)

    async def run():
        await client.funding_rate_history("BTCUSDT", limit=1200)
        await client.open_interest_history("ETHUSDT", period="1h", limit=700)

    asyncio.run(run())
    assert calls == [
        ("/fapi/v1/fundingRate", {"symbol": "BTCUSDT", "limit": 1000}),
        ("/futures/data/openInterestHist", {"symbol": "ETHUSDT", "period": "1h", "limit": 500}),
    ]


def test_open_interest_history_rejects_unknown_period():
    client = PublicFuturesClient("https://fapi.binance.com")
    try:
        asyncio.run(client.open_interest_history("BTCUSDT", period="2d"))
    except ValueError as exc:
        assert "Unsupported" in str(exc)
    else:
        raise AssertionError("Unsupported period should be rejected")

def test_history_parses_iso8601_timestamps_with_and_without_fractional_seconds(tmp_path):
    store = MarketStore(tmp_path / "mixed-timestamps.db")
    with store.connect() as conn:
        conn.executemany(
            "INSERT INTO funding_rates(symbol,funding_time,funding_rate) VALUES(?,?,?)",
            [
                ("BTCUSDT", "2026-06-15T00:00:00.123+00:00", 0.0001),
                ("BTCUSDT", "2026-06-16T00:00:00+00:00", 0.0002),
            ],
        )
        conn.executemany(
            """INSERT INTO open_interest_history
            (symbol,period,timestamp,sum_open_interest) VALUES(?,?,?,?)""",
            [
                ("BTCUSDT", "1h", "2026-06-15T00:00:00.123+00:00", 1000),
                ("BTCUSDT", "1h", "2026-06-16T00:00:00+00:00", 1100),
            ],
        )

    funding = store.funding_history("BTCUSDT")
    open_interest = store.open_interest_history("BTCUSDT")
    assert len(funding) == 2
    assert len(open_interest) == 2
    assert funding["funding_time"].is_monotonic_increasing
    assert open_interest["timestamp"].is_monotonic_increasing
