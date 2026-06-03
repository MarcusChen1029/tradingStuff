from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
from xgboost import XGBClassifier

DEFAULT_HYPERPARAMS: dict = {
    "n_estimators": 200,
    "max_depth": 4,
    "learning_rate": 0.05,
    "subsample": 0.9,
    "colsample_bytree": 0.9,
    "eval_metric": "logloss",
    "random_state": 0,
}


@dataclass
class TrainedModel:
    clf: XGBClassifier
    feature_names: list[str]
    threshold: float = 0.5


def _clean(X: pd.DataFrame, y: pd.Series) -> tuple[pd.DataFrame, pd.Series]:
    df = X.copy()
    df["__y__"] = y
    df = df.dropna()
    return df.drop(columns="__y__"), df["__y__"].astype(int)


def train_xgb(
    X: pd.DataFrame,
    y: pd.Series,
    hyperparams: dict | None = None,
    threshold: float = 0.5,
) -> TrainedModel:
    Xc, yc = _clean(X, y)
    params = {**DEFAULT_HYPERPARAMS, **(hyperparams or {})}
    clf = XGBClassifier(**params)
    clf.fit(Xc, yc)
    return TrainedModel(clf=clf, feature_names=list(Xc.columns), threshold=threshold)


def predict_proba_up(model: TrainedModel, X: pd.DataFrame) -> pd.Series:
    Xc = X[model.feature_names]
    proba = model.clf.predict_proba(Xc)[:, 1]
    return pd.Series(proba, index=X.index)


def decide_position(prob_up: pd.Series, threshold: float) -> pd.Series:
    """long/flat: 1 when probability of 'up' exceeds threshold, else 0."""
    return (prob_up > threshold).astype(int)
