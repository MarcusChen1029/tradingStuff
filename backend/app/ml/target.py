from __future__ import annotations

import pandas as pd


def build_labels(bars: pd.DataFrame) -> pd.Series:
    """Label for bar t is 1 if the *next* bar closes higher than bar t's close,
    else 0. The final bar has no successor, so its label is NaN."""
    nxt = bars["close"].shift(-1)
    label = (nxt > bars["close"]).astype("float")
    return label.where(nxt.notna())
