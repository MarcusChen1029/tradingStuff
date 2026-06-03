import numpy as np
import pandas as pd

from app.ml.target import build_labels


def test_labels_known():
    bars = pd.DataFrame({"close": [10.0, 11, 10.5, 12, 12]})
    y = build_labels(bars)
    assert y.iloc[0] == 1.0  # 11 > 10
    assert y.iloc[1] == 0.0  # 10.5 < 11
    assert y.iloc[2] == 1.0  # 12 > 10.5
    assert y.iloc[3] == 0.0  # 12 is not > 12
    assert np.isnan(y.iloc[4])  # no next bar


def test_labels_length_matches(sample_bars):
    y = build_labels(sample_bars)
    assert len(y) == len(sample_bars)
    assert y.iloc[:-1].isin([0.0, 1.0]).all()
