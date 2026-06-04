from __future__ import annotations

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.deps import get_broadcaster

router = APIRouter()


@router.websocket("/ws")
async def ws_endpoint(websocket: WebSocket):
    b = get_broadcaster()
    q = await b.subscribe()
    await websocket.accept()
    try:
        while True:
            event = await q.get()
            await websocket.send_json(event)
    except WebSocketDisconnect:
        pass
    finally:
        b.unsubscribe(q)
