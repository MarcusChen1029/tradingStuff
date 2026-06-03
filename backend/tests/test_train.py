import numpy as np
import pandas as pd

from app.ml.train import decide_position, predict_proba_up, train_xgb


def test_training_learns_separable_signal():
    rng = np.random.default_rng(0)
    n = 500
    f = rng.normal(size=n)
    X = pd.DataFrame({"f": f, "noise": rng.normal(size=n)})
    y = pd.Series((f > 0).astype(float))  # label fully determined by f
    model = train_xgb(X, y, hyperparams={"n_estimators": 50})
    pos = decide_position(predict_proba_up(model, X), model.threshold)
    acc = (pos.values == y.values).mean()
    assert acc > 0.9
    assert set(pos.unique()).issubset({0, 1})


def test_predict_handles_nan_warmup_rows():
    X = pd.DataFrame(
        {"f": [np.nan, 1.0, -1.0, np.nan, 2.0], "noise": [0.0, 0.1, -0.1, 0.2, 0.3]}
    )
    y = pd.Series([np.nan, 1.0, 0.0, np.nan, 1.0])
    model = train_xgb(X, y)
    prob = predict_proba_up(model, X)  # XGBoost treats NaN as missing; must not raise
    assert len(prob) == len(X)
    assert prob.between(0, 1).all()


def test_feature_names_recorded():
    X = pd.DataFrame({"a": [0.1, 0.2, 0.3, 0.4], "b": [1.0, 0.0, 1.0, 0.0]})
    y = pd.Series([1.0, 0.0, 1.0, 0.0])
    model = train_xgb(X, y)
    assert model.feature_names == ["a", "b"]
