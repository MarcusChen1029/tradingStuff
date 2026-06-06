from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import LiveSession, Model
from app.deps import (
    get_broker_factory,
    get_data_source,
    get_manager,
    get_session,
)
from app.services import model_service

router = APIRouter(prefix="/api", tags=["live"])


@router.get("/models/{model_id}/live/account")
def live_account_route(
    model_id: int,
    s: Session = Depends(get_session),
    broker_factory=Depends(get_broker_factory),
):
    """Authoritative live account snapshot read straight from the model's own
    broker account (Alpaca in production). Source of truth — unaffected by gaps
    in our own recorded trade log."""
    m = s.get(Model, model_id)
    if not m:
        raise HTTPException(404, "Model not found")

    broker = broker_factory(m)
    account = broker.get_account()
    position = broker.get_position(m.ticker)
    sess = (
        s.query(LiveSession)
        .filter_by(model_id=model_id)
        .order_by(LiveSession.id.desc())
        .first()
    )
    starting_cash = sess.starting_cash if sess else 100000.0

    return {
        "ticker": m.ticker,
        "cash": account.cash,
        "equity": account.equity,
        "last_equity": account.last_equity,
        "starting_cash": starting_cash,
        "position": None
        if not position or position.qty == 0
        else {
            "symbol": position.symbol,
            "qty": position.qty,
            "avg_price": position.avg_price,
            "current_price": position.current_price,
            "market_value": position.market_value,
            "unrealized_pl": position.unrealized_pl,
        },
    }


@router.get("/models/{model_id}/live/activities")
def live_activities_route(
    model_id: int,
    limit: int = 50,
    s: Session = Depends(get_session),
    broker_factory=Depends(get_broker_factory),
):
    """Authoritative fill history from the model's broker account, newest first."""
    m = s.get(Model, model_id)
    if not m:
        raise HTTPException(404, "Model not found")
    fills = broker_factory(m).list_fills(m.ticker, limit)
    return [
        {
            "timestamp": f.timestamp.isoformat(),
            "side": f.side,
            "qty": f.qty,
            "price": f.price,
        }
        for f in fills
    ]


@router.post("/models/{model_id}/live/start")
def start_route(
    model_id: int,
    s: Session = Depends(get_session),
    ds=Depends(get_data_source),
    manager=Depends(get_manager),
    broker_factory=Depends(get_broker_factory),
):
    m = s.get(Model, model_id)
    if not m:
        raise HTTPException(404, "Model not found")
    try:
        model_service.start_live(
            s,
            model_id,
            manager=manager,
            data_source=ds,
            broker=broker_factory(m),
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
