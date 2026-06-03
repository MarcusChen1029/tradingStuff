from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.backtest.metrics import (
    equity_from_returns,
    max_drawdown,
    periods_per_year,
    sharpe,
    total_return,
)
from app.features.indicators import returns
from app.features.pipeline import build_features
from app.ml.target import build_labels
from app.ml.train import decide_position, predict_proba_up, train_xgb


@dataclass
class BacktestResult:
    equity: pd.Series
    benchmark_equity: pd.Series
    positions: pd.Series
    trades: pd.DataFrame
    metrics: dict


def _trade_stats(held: pd.Series, net: pd.Series) -> tuple[pd.DataFrame, int, float]:
    """Group consecutive held==1 runs into round-trip trades (net of costs)."""
    rows: list[dict] = []
    in_pos = False
    start = None
    cum = 1.0
    for t in held.index:
        h = held.loc[t]
        if h == 1 and not in_pos:
            in_pos, start, cum = True, t, 1.0
        if in_pos:
            cum *= 1.0 + net.loc[t]
        if h == 0 and in_pos:
            in_pos = False
            rows.append({"entry_time": start, "exit_time": t, "return": cum - 1.0})
    if in_pos:
        rows.append(
            {"entry_time": start, "exit_time": held.index[-1], "return": cum - 1.0}
        )
    df = pd.DataFrame(rows, columns=["entry_time", "exit_time", "return"])
    num = len(df)
    win = float((df["return"] > 0).mean()) if num else 0.0
    return df, num, win


def walk_forward_backtest(
    bars: pd.DataFrame,
    enabled_features: list[str],
    hyperparams: dict | None = None,
    threshold: float = 0.5,
    n_splits: int = 5,
    slippage_bps: float = 2.0,
    resolution: str = "15Min",
) -> BacktestResult:
    X = build_features(bars, enabled_features)
    feat_cols = list(X.columns)
    data = X.copy()
    data["__y__"] = build_labels(bars)
    data["__r__"] = returns(bars["close"])

    mask = (
        data[feat_cols].notna().all(axis=1)
        & data["__y__"].notna()
        & data["__r__"].notna()
    )
    usable = data[mask]
    if len(usable) < (n_splits + 1) * 10:
        raise ValueError(
            f"Not enough data for walk-forward backtest: {len(usable)} usable rows"
        )

    folds = np.array_split(np.arange(len(usable)), n_splits + 1)
    positions = pd.Series(0, index=usable.index, dtype=int)
    for k in range(1, n_splits + 1):
        tr = np.concatenate(folds[:k])
        te = folds[k]
        model = train_xgb(
            usable.iloc[tr][feat_cols],
            usable.iloc[tr]["__y__"].astype(int),
            hyperparams,
            threshold,
        )
        prob = predict_proba_up(model, usable.iloc[te][feat_cols])
        positions.iloc[te] = decide_position(prob, threshold).values

    oos = usable.index[folds[1][0]:]
    pos = positions.loc[oos]
    asset_ret = usable.loc[oos, "__r__"]
    held = pos.shift(1).fillna(0).astype(int)
    gross = held * asset_ret
    cost = held.diff().abs().fillna(float(held.iloc[0])) * (slippage_bps / 1e4)
    net = gross - cost

    equity = equity_from_returns(net)
    benchmark = equity_from_returns(asset_ret)
    trades_df, num_trades, win = _trade_stats(held, net)
    ppy = periods_per_year(resolution)

    metrics = {
        "total_return": total_return(equity),
        "benchmark_return": total_return(benchmark),
        "sharpe": sharpe(net, ppy),
        "max_drawdown": max_drawdown(equity),
        "win_rate": win,
        "num_trades": int(num_trades),
        "periods_per_year": ppy,
    }
    return BacktestResult(
        equity=equity,
        benchmark_equity=benchmark,
        positions=pos,
        trades=trades_df,
        metrics=metrics,
    )
