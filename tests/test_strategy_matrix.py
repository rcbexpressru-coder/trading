from datetime import datetime, timezone
import numpy as np
import pandas as pd
from vxnqr.strategy_matrix import build_strategy_matrix


def _candles(count=240):
    times=pd.date_range("2026-01-01",periods=count,freq="h",tz="UTC")
    close=100+np.arange(count)*0.05+np.sin(np.arange(count)/4)
    return pd.DataFrame({"open_time":times-pd.Timedelta(hours=1),"close_time":times-pd.Timedelta(seconds=1),
        "open":close-0.1,"high":close+0.5,"low":close-0.5,"close":close,"volume":100+np.arange(count)%7})


def test_insufficient_history_is_not_scored():
    r=build_strategy_matrix(_candles(204),as_of="2026-02-01T00:00:00Z")
    assert r["status"]=="INSUFFICIENT_DATA" and r["strategy_coverage"]==0


def test_only_closed_candles_at_cutoff_are_used():
    f=_candles(240); cutoff=f.iloc[229]["close_time"]; future=f.iloc[[230]].copy()
    future["close_time"]=pd.Timestamp("2027-01-01T00:00:00Z"); future["close"]=1_000_000
    r=build_strategy_matrix(pd.concat([f,future],ignore_index=True),as_of=cutoff)
    assert r["candle_count"]==230 and r["last_close"]==float(f.iloc[229]["close"])


def test_prefix_invariance_at_historical_cutoff():
    f=_candles(240); prefix=f.iloc[:230].copy(); cutoff=prefix.iloc[-1]["close_time"]
    a=build_strategy_matrix(prefix,as_of=cutoff); b=build_strategy_matrix(f,as_of=cutoff)
    assert a["last_close"]==b["last_close"]
    assert a["directional_balance"]==b["directional_balance"]
    assert [(x["strategy"],x["state"]) for x in a["strategies"]]==[(x["strategy"],x["state"]) for x in b["strategies"]]


def test_five_strategies_are_explicit_and_non_probabilistic():
    r=build_strategy_matrix(_candles(),as_of="2026-02-01T00:00:00Z")
    assert r["strategy_coverage"]==5 and len(r["strategies"])==5
    assert all(x["state"] in {"BULLISH","BEARISH","NEUTRAL"} for x in r["strategies"])
    assert "probability" not in r
