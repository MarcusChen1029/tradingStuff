from __future__ import annotations

from fastapi import APIRouter, Depends

from app.deps import get_broker

router = APIRouter(prefix="/api", tags=["market"])


@router.get("/market/clock")
def clock(broker=Depends(get_broker)):
    c = broker.get_clock()
    ts = c.timestamp
    return {"is_open": c.is_open, "timestamp": ts.isoformat() if hasattr(ts, "isoformat") else str(ts)}
