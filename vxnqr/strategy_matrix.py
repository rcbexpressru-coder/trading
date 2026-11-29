"""Stage 39: multi-strategy evidence matrix; descriptive states, never order signals."""
from __future__ import annotations
from datetime import datetime, timezone
import pandas as pd
from vxnqr.indicators import add_indicators

SCHEMA_VERSION = "stage39-strategy-matrix-v1"


def build_strategy_matrix(candles: pd.DataFrame, as_of=None) -> dict:
    """Evaluate five fixed rule hypotheses on fully closed candles only."""
    data = candles.copy() if candles is not None else pd.DataFrame()
    if not data.empty:
        required={"open","high","low","close","volume","close_time"}
        missing=required.difference(data.columns)
        if missing: raise ValueError(f"Missing required candle columns: {', '.join(sorted(missing))}")
        cutoff=pd.Timestamp(as_of or datetime.now(timezone.utc))
        cutoff=cutoff.tz_localize("UTC") if cutoff.tzinfo is None else cutoff.tz_convert("UTC")
        times=pd.to_datetime(data["close_time"],utc=True,errors="coerce")
        data=data.loc[times.notna() & (times<=cutoff)].copy()
        data["_close_time_utc"]=times.loc[data.index]
        if "open_time" in data: data=data.sort_values("open_time")
        data=data.drop_duplicates("_close_time_utc",keep="last").reset_index(drop=True)
    if len(data)<205:
        return {"schema_version":SCHEMA_VERSION,"status":"INSUFFICIENT_DATA","candle_count":len(data),
                "source_close_time":None,"last_close":None,"directional_balance":None,
                "vote_agreement_pct":None,"active_votes":0,"strategy_coverage":0,"strategy_total":5,
                "strategies":[],"conflicts":[],"limitations":["At least 205 fully closed candles are required for EMA200 context and rolling references."]}
    enriched=add_indicators(data); row=enriched.iloc[-1]
    close=float(row["close"]); volume=float(row["volume"]); strategies=[]
    def add(name,direction,rationale,inputs=None):
        strategies.append({"strategy":name,"state":"BULLISH" if direction>0 else "BEARISH" if direction<0 else "NEUTRAL",
                           "direction":int(direction),"weight":1.0,"rationale":rationale,"inputs":inputs or {}})
    e20,e50,e200=(row.get(f"ema_{p}") for p in (20,50,200))
    if all(pd.notna(v) for v in (e20,e50,e200)):
        d=1 if close>e20>e50>e200 else -1 if close<e20<e50<e200 else 0
        add("EMA trend",d,"Ordered bullish EMA stack" if d>0 else "Ordered bearish EMA stack" if d<0 else "EMA stack mixed or compressed",
            {"close":close,"ema20":float(e20),"ema50":float(e50),"ema200":float(e200)})
    else: add("EMA trend",0,"EMA context unavailable",{"available":False})
    hist=row.get("macd_hist")
    if pd.notna(hist):
        d=1 if hist>0 else -1 if hist<0 else 0
        add("MACD momentum",d,f"MACD histogram {float(hist):.8g}",{"macd":float(row["macd"]),"signal":float(row["macd_signal"]),"histogram":float(hist)})
    else: add("MACD momentum",0,"MACD context unavailable",{"available":False})
    rsi=row.get("rsi_14")
    if pd.notna(rsi):
        d=1 if rsi<=30 else -1 if rsi>=70 else 0
        add("RSI mean reversion",d,"RSI at/below 30: oversold condition" if d>0 else "RSI at/above 70: overbought condition" if d<0 else "RSI inside neutral band",
            {"rsi14":float(rsi),"lower_threshold":30,"upper_threshold":70})
    else: add("RSI mean reversion",0,"RSI context unavailable",{"available":False})
    lower,upper=row.get("bb_lower"),row.get("bb_upper")
    if pd.notna(lower) and pd.notna(upper):
        d=1 if close<=lower else -1 if close>=upper else 0
        add("Bollinger reversion",d,"Close at/below lower Bollinger Band" if d>0 else "Close at/above upper Bollinger Band" if d<0 else "Close inside Bollinger Bands",
            {"lower":float(lower),"upper":float(upper),"close":close})
    else: add("Bollinger reversion",0,"Bollinger context unavailable",{"available":False})
    prior=enriched.iloc[:-1].tail(20)
    ph=pd.to_numeric(prior["high"],errors="coerce").max()
    pl=pd.to_numeric(prior["low"],errors="coerce").min()
    pv=pd.to_numeric(prior["volume"],errors="coerce").median()
    if len(prior)==20 and pd.notna(ph) and pd.notna(pl) and pd.notna(pv) and pv>0:
        multiple=volume/float(pv)
        d=1 if close>ph and multiple>=1.5 else -1 if close<pl and multiple>=1.5 else 0
        add("Volume breakout",d,"Upside close breakout with elevated volume" if d>0 else "Downside close breakout with elevated volume" if d<0 else "No close breakout with 1.5x baseline volume",
            {"prior20_high":float(ph),"prior20_low":float(pl),"prior20_median_volume":float(pv),"current_volume":volume,"volume_multiple":round(multiple,4),"minimum_multiple":1.5})
    else: add("Volume breakout",0,"Prior 20-bar reference unavailable",{"available":False})
    active=[x for x in strategies if x["direction"]!=0]
    bullish=sum(x["weight"] for x in active if x["direction"]>0)
    bearish=sum(x["weight"] for x in active if x["direction"]<0)
    total=bullish+bearish
    balance=(bullish-bearish)/len(strategies)*100
    agreement=max(bullish,bearish)/total*100 if total else 0.0
    conflicts=[x["strategy"] for x in active] if bullish and bearish else []
    if not active: status="NO_ACTIVE_VIEW"
    elif len(active)<2: status="LOW_COVERAGE"
    elif agreement<60: status="DISAGREEMENT"
    elif bullish>bearish: status="BULLISH_RESEARCH_CONSENSUS"
    else: status="BEARISH_RESEARCH_CONSENSUS"
    return {"schema_version":SCHEMA_VERSION,"status":status,"candle_count":len(enriched),
            "source_close_time":pd.Timestamp(row["_close_time_utc"]).isoformat(),"last_close":close,
            "directional_balance":round(balance,1),"vote_agreement_pct":round(agreement,1),
            "active_votes":len(active),"strategy_coverage":len(strategies),"strategy_total":5,
            "bullish_votes":sum(x["direction"]>0 for x in active),"bearish_votes":sum(x["direction"]<0 for x in active),
            "neutral_votes":sum(x["direction"]==0 for x in strategies),"conflicts":conflicts,"strategies":strategies,
            "limitations":["Five fixed research hypotheses, not optimized or independently validated strategies.",
                           "Vote agreement and directional balance are not probabilities, confidence estimates or expected returns.",
                           "RSI and Bollinger rules are contrarian hypotheses and can disagree with trend/momentum rules.",
                           "Volume breakout references the prior 20 closed bars only; current candle is excluded.",
                           "No fees, funding, slippage, latency, leverage, liquidation, portfolio exposure or execution are simulated.",
                           "Outputs are descriptive research states, not recommendations or orders."]}
