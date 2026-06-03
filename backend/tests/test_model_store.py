import pandas as pd

from app.ml.model_store import load_config, load_model, save_model
from app.ml.train import predict_proba_up, train_xgb


def test_save_load_roundtrip(tmp_path):
    X = pd.DataFrame({"f": [0.1, 0.2, 0.3, 0.4, 0.5, 0.6], "g": [1.0, 0, 1, 0, 1, 0]})
    y = pd.Series([1.0, 0, 1, 0, 1, 0])
    model = train_xgb(X, y, hyperparams={"n_estimators": 20})
    cfg = {"features": ["f", "g"], "threshold": 0.5, "ticker": "TSLA"}

    save_model(model, model_id=1, version=1, config=cfg, base_dir=str(tmp_path))
    loaded = load_model(1, 1, base_dir=str(tmp_path))

    pd.testing.assert_series_equal(
        predict_proba_up(model, X), predict_proba_up(loaded, X)
    )
    assert loaded.feature_names == model.feature_names
    assert load_config(1, 1, base_dir=str(tmp_path))["ticker"] == "TSLA"
