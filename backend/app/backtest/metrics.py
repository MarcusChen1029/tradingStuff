from __future__ import annotations

import numpy as np
import pandas as pd

# Approx number of intraday bars per trading year, by resolution.
_BARS_PER_DAY = {"5Min": 78, "15Min": 26, "30Min": 13, "60Min": 7}


def periods_per_year(resolution: str) -> int:
    return 252 * _BARS_PER_DAY.get(resolution, 1)


def equity_from_returns(strategy_returns: pd.Series) -> pd.Series:
    return (1.0 + strategy_returns.fillna(0.0)).cumprod()


def total_return(equity: pd.Series) -> float:
    if len(equity) == 0:
        return 0.0
    return float(equity.iloc[-1] - 1.0)


def sharpe(strategy_returns: pd.Series, ppy: int) -> float:
    r = strategy_returns.dropna()
    sd = r.std(ddof=0)
    if len(r) < 2 or sd == 0:
        return 0.0
    return float((r.mean() / sd) * np.sqrt(ppy))


def max_drawdown(equity: pd.Series) -> float:
    if len(equity) == 0:
        return 0.0
    peak = equity.cummax()
    return float((equity / peak - 1.0).min())
