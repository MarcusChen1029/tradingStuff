from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Model
from app.deps import get_broker, get_data_source, get_manager, get_session
from app.services import model_service

router = APIRouter(prefix="/api", tags=["live"])


@router.post("/models/{model_id}/live/start")
def start_route(
    model_id: int,
    s: Session = Depends(get_session),
    ds=Depends(get_data_source),
    broker=Depends(get_broker),
    manager=Depends(get_manager),
):
    try:
        model_service.start_live(
            s,
            model_id,
            manager=manager,
            data_source=ds,
            broker=broker,
            trading_mode=settings.trading_mode,
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"status": "live"}


@router.post("/models/{model_id}/live/pause")
def pause_route(
    model_id: int, s: Session = Depends(get_session), manager=Depends(get_manager)
):
    manager.pause(model_id)
    m = s.get(Model, model_id)
    if m:
        m.status = "paused"
        s.commit()
    return {"status": "paused"}


@router.post("/models/{model_id}/live/resume")
def resume_route(
    model_id: int, s: Session = Depends(get_session), manager=Depends(get_manager)
):
    manager.resume(model_id)
    m = s.get(Model, model_id)
    if m:
        m.status = "live"
        s.commit()
    return {"status": "live"}


@router.post("/models/{model_id}/live/stop")
def stop_route(
    model_id: int, s: Session = Depends(get_session), manager=Depends(get_manager)
):
    model_service.stop_live(s, model_id, manager=manager)
    return {"status": "stopped"}


@router.post("/models/{model_id}/live/tick-now")
def tick_now_route(model_id: int, manager=Depends(get_manager)):
    """Debug / verification: force an immediate tick instead of waiting for
    the scheduler's next interval. No-op (and no error) if the model isn't
    registered or the market is closed."""
    status = manager.status(model_id)
    if status is None:
        raise HTTPException(404, "Model is not registered with the live manager")
    manager.tick_now(model_id)
    return {"status": status, "ticked": True}
