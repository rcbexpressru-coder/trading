import numpy as np
import pandas as pd
from vxnqr.portfolio_risk import portfolio_risk


def test_portfolio_risk_reports_correlated_historical_risk():
    rng=np.random.default_rng(7)
    base=rng.normal(0,.8,200)
    frame=pd.DataFrame({"BTC":base,"ETH":base*.9+rng.normal(0,.1,200),"ALT":rng.normal(0,1,200)})
    result=portfolio_risk(frame,{"BTC":.5,"ETH":.5})
    assert result["status"]=="COMPLETED"
    assert result["correlation"].loc["BTC","ETH"] > .9
    assert result["max_drawdown_pct"] <= 0


def test_portfolio_risk_requires_complete_sample():
    result=portfolio_risk(pd.DataFrame({"BTC":[1,2]}),{"BTC":1})
    assert result["status"]=="INSUFFICIENT_DATA"
