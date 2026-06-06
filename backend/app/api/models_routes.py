from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.schemas import CredentialsRequest, CreateModelRequest
from app.db.models import BacktestResult, EquityPoint, Model, Trade
from app.deps import get_data_source, get_session, validate_credentials
from app.features.registry import feature_metadata
from app.services import model_service

router = APIRouter(prefix="/api", tags=["models"])


def _mask_key(key: str | None) -> str | None:
    if not key:
        return None
    return f"{key[:4]}…{key[-4:]}" if len(key) >= 8 else "set"


def _model_dict(m: Model) -> dict:
    return {
        "id": m.id,
        "name": m.name,
        "ticker": m.ticker,
        "bar_resolution": m.bar_resolution,
        "status": m.status,
        "current_version": m.current_version,
        "threshold": m.threshold,
        "risk_config": m.risk_config,
        # Never expose the secret. Surface only whether custom keys exist and a
        # masked preview of the API key.
        "has_custom_keys": bool(m.alpaca_api_key and m.alpaca_secret_key),
        "masked_api_key": _mask_key(m.alpaca_api_key),
    }


@router.get("/features")
def list_features():
    return feature_metadata()


@router.get("/models")
def list_models(s: Session = Depends(get_session)):
    return [_model_dict(m) for m in s.query(Model).order_by(Model.id.desc()).all()]


@router.post("/models")
def create_model_route(req: CreateModelRequest, s: Session = Depends(get_session)):
    m = model_service.create_model(
        s,
        name=req.name,
        ticker=req.ticker,
        bar_resolution=req.bar_resolution,
        feature_config=req.feature_config,
        hyperparams=req.hyperparams,
        risk_config=req.risk_config,
        threshold=req.threshold,
    )
    return _model_dict(m)


@router.put("/models/{model_id}/credentials")
def set_credentials_route(
    model_id: int, req: CredentialsRequest, s: Session = Depends(get_session)
):
    """Set or clear a model's per-account Alpaca keys. Blank values clear them
    (the model falls back to the global keys). Non-blank keys are verified
    against the broker before being stored."""
    m = s.get(Model, model_id)
    if not m:
        raise HTTPException(404, "Model not found")

    api_key = req.api_key.strip()
    secret_key = req.secret_key.strip()
    if api_key or secret_key:
        if not (api_key and secret_key):
            raise HTTPException(400, "Both api_key and secret_key are required")
        err = validate_credentials(api_key, secret_key)
        if err:
            raise HTTPException(400, f"Credentials rejected by broker: {err}")

    m = model_service.set_credentials(
        s, model_id, api_key=api_key, secret_key=secret_key
    )
    return _model_dict(m)


@router.get("/models/{model_id}")
def get_model(model_id: int, s: Session = Depends(get_session)):
    m = s.get(Model, model_id)
    if not m:
        raise HTTPException(404, "Model not found")
    bt = (
        s.query(BacktestResult)
        .filter_by(model_id=model_id)
        .order_by(BacktestResult.id.desc())
        .first()
    )
    d = _model_dict(m)
    d["backtest"] = (
        None
        if not bt
        else {
            "total_return": bt.total_return,
            "benchmark_return": bt.benchmark_return,
            "sharpe": bt.sharpe,
            "max_drawdown": bt.max_drawdown,
            "win_rate": bt.win_rate,
            "num_trades": bt.num_trades,
        }
    )
    return d


@router.post("/models/{model_id}/train")
def train_route(
    model_id: int, s: Session = Depends(get_session), ds=Depends(get_data_source)
):
    try:
        run = model_service.train_model(s, model_id, ds)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"training_run_id": run.id, "status": run.status, "metrics": run.metrics}


@router.get("/models/{model_id}/equity")
def equity_route(
    model_id: int, source: str = "backtest", s: Session = Depends(get_session)
):
    pts = (
        s.query(EquityPoint)
        .filter_by(model_id=model_id, source=source)
        .order_by(EquityPoint.timestamp)
        .all()
    )
    return [
        {
            "timestamp": p.timestamp.isoformat(),
            "equity": p.equity,
            "benchmark_equity": p.benchmark_equity,
        }
        for p in pts
    ]


@router.get("/models/{model_id}/trades")
def trades_route(
    model_id: int, source: str = "live", s: Session = Depends(get_session)
):
    ts = (
        s.query(Trade)
        .filter_by(model_id=model_id, source=source)
        .order_by(Trade.timestamp)
        .all()
    )
    return [
        {
            "timestamp": t.timestamp.isoformat(),
            "side": t.side,
            "qty": t.qty,
            "price": t.price,
            "pnl": t.pnl,
        }
        for t in ts
    ]
