from __future__ import annotations

import json
from pathlib import Path

import joblib

from app.ml.train import TrainedModel


def model_dir(model_id: int, version: int, base_dir: str = "data/models") -> Path:
    return Path(base_dir) / str(model_id) / f"v{version}"


def save_model(
    trained: TrainedModel,
    model_id: int,
    version: int,
    config: dict,
    base_dir: str = "data/models",
) -> str:
    d = model_dir(model_id, version, base_dir)
    d.mkdir(parents=True, exist_ok=True)
    joblib.dump(trained, d / "model.joblib")
    (d / "config.json").write_text(json.dumps(config, indent=2, default=str))
    return str(d)


def load_model(
    model_id: int, version: int, base_dir: str = "data/models"
) -> TrainedModel:
    return joblib.load(model_dir(model_id, version, base_dir) / "model.joblib")


def load_config(model_id: int, version: int, base_dir: str = "data/models") -> dict:
    return json.loads(
        (model_dir(model_id, version, base_dir) / "config.json").read_text()
    )
