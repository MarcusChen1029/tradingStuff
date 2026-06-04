from fastapi.testclient import TestClient

from app import deps
from app.main import app


def test_websocket_delivers_broadcast_event():
    with TestClient(app) as c:
        with c.websocket_connect("/ws") as ws:
            loop = deps._loop_holder["loop"]
            assert loop is not None
            deps.broadcaster.publish_threadsafe({"type": "hello", "n": 1}, loop)
            assert ws.receive_json() == {"type": "hello", "n": 1}
