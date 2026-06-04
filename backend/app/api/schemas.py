from __future__ import annotations

from pydantic import BaseModel


class CreateModelRequest(BaseModel):
    name: str
    ticker: str
    bar_resolution: str = "15Min"
    feature_config: dict | None = None
    hyperparams: dict | None = None
    risk_config: dict | None = None
    threshold: float = 0.5
