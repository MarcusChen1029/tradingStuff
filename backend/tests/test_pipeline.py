import pandas as pd
import pytest

from app.features.pipeline import build_features
from app.features.registry import FEATURES, default_features, feature_metadata


def test_default_features_subset_of_registry():
    assert len(default_features()) > 0
    assert set(default_features()).issubset(FEATURES.keys())


def test_build_features_columns(sample_bars):
    X = build_features(sample_bars, default_features())
    assert len(X) == len(sample_bars)
    assert "rsi_14" in X.columns
    assert any(c.startswith("ret_lag_") for c in X.columns)


def test_no_lookahead(sample_bars):
    enabled = default_features()
    full = build_features(sample_bars, enabled)
    trunc = build_features(sample_bars.iloc[:60], enabled)
    pd.testing.assert_frame_equal(full.iloc[:60], trunc)


def test_unknown_feature_raises(sample_bars):
    with pytest.raises(KeyError):
        build_features(sample_bars, ["does_not_exist"])


def test_feature_metadata_shape():
    md = feature_metadata()
    assert md and all({"key", "label", "group", "default_on"} <= set(d) for d in md)


def test_empty_features_returns_empty_frame(sample_bars):
    result = build_features(sample_bars, [])
    assert list(result.columns) == []
    assert len(result) == len(sample_bars)


def test_no_lookahead_all_features(sample_bars):
    enabled = list(FEATURES.keys())  # exercise every builder, not just defaults
    full = build_features(sample_bars, enabled)
    trunc = build_features(sample_bars.iloc[:80], enabled)
    pd.testing.assert_frame_equal(full.iloc[:80], trunc)
