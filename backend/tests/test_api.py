from functools import partial

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import deps
from app.broker.fake_broker import FakeBroker
from app.data.fake_source import FakeDataSource
from app.db.models import Base
from app.live.manager import LiveManager
from app.main import app
from app.services.model_service import record_tick


class FakeScheduler:
    def __init__(self):
        self.jobs = {}

    def add_job(self, j, f, s):
        self.jobs[j] = f

    def pause_job(self, j):
        pass

    def resume_job(self, j):
        pass

    def remove_job(self, j):
        self.jobs.pop(j, None)

    def has_job(self, j):
        return j in self.jobs


@pytest.fixture
def client(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path}/api.db", future=True)
    Base.metadata.create_all(eng)
    TestingSession = sessionmaker(bind=eng, expire_on_commit=False, future=True)

    def _get_session():
        s = TestingSession()
        try:
            yield s
        finally:
            s.close()

    ds = FakeDataSource(seed=1)
    broker = FakeBroker(cash=10000.0, slippage_bps=0.0)
    mgr = LiveManager(
        FakeScheduler(), on_tick=partial(record_tick, lambda: TestingSession(), None, None)
    )

    app.dependency_overrides[deps.get_session] = _get_session
    app.dependency_overrides[deps.get_data_source] = lambda: ds
    app.dependency_overrides[deps.get_broker] = lambda: broker
    app.dependency_overrides[deps.get_broker_factory] = lambda: (lambda _m: broker)
    app.dependency_overrides[deps.get_manager] = lambda: mgr
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def test_features_endpoint(client):
    r = client.get("/api/features")
    assert r.status_code == 200
    assert any(f["key"] == "rsi_14" for f in r.json())


def test_market_clock(client):
    assert client.get("/api/market/clock").json()["is_open"] in (True, False)


def test_full_model_flow(client):
    r = client.post(
        "/api/models",
        json={
            "name": "e2e",
            "ticker": "TSLA",
            "bar_resolution": "15Min",
            "hyperparams": {"n_estimators": 20, "n_jobs": 1},
            "risk_config": {"max_position_pct": 0.5},
        },
    )
    assert r.status_code == 200
    mid = r.json()["id"]

    assert client.get("/api/models").json()[0]["id"] == mid

    r = client.post(f"/api/models/{mid}/train")
    assert r.status_code == 200
    assert r.json()["status"] == "finished"

    assert client.get(f"/api/models/{mid}").json()["status"] == "trained"
    assert len(client.get(f"/api/models/{mid}/equity?source=backtest").json()) > 0

    assert client.post(f"/api/models/{mid}/live/start").status_code == 200
    assert client.get(f"/api/models/{mid}").json()["status"] == "live"

    # tick-now forces an immediate scheduler tick (used to verify the bot fires)
    r = client.post(f"/api/models/{mid}/live/tick-now")
    assert r.status_code == 200 and r.json()["ticked"] is True
    assert client.post("/api/models/999/live/tick-now").status_code == 404

    assert client.post(f"/api/models/{mid}/live/pause").status_code == 200
    assert client.get(f"/api/models/{mid}").json()["status"] == "paused"
    assert client.post(f"/api/models/{mid}/live/stop").status_code == 200
    assert client.get(f"/api/models/{mid}").json()["status"] == "stopped"

    assert any(e["type"] == "bot_started" for e in client.get("/api/events").json())


def test_live_account_and_activities_from_broker(client):
    """The account/activities endpoints report authoritative broker state,
    independent of our recorded trade log."""
    r = client.post(
        "/api/models",
        json={"name": "acct", "ticker": "TSLA", "bar_resolution": "15Min"},
    )
    mid = r.json()["id"]

    acct = client.get(f"/api/models/{mid}/live/account")
    assert acct.status_code == 200
    body = acct.json()
    assert body["ticker"] == "TSLA"
    assert body["equity"] == 10000.0  # FakeBroker starting cash from fixture
    assert body["position"] is None  # flat before any trade

    acts = client.get(f"/api/models/{mid}/live/activities")
    assert acts.status_code == 200 and acts.json() == []

    assert client.get("/api/models/999/live/account").status_code == 404


def test_set_credentials_masks_secret(client, monkeypatch):
    # Force fake mode so credential validation is skipped (no network); this
    # test exercises the store / mask / clear logic, not broker validation.
    from app.config import settings as _settings

    monkeypatch.setattr(_settings, "data_source", "fake")

    r = client.post(
        "/api/models",
        json={"name": "creds", "ticker": "TSLA", "bar_resolution": "15Min"},
    )
    mid = r.json()["id"]
    assert r.json()["has_custom_keys"] is False

    # fake mode skips broker validation, so keys are stored as-is
    r = client.put(
        f"/api/models/{mid}/credentials",
        json={"api_key": "PKTESTKEY1234", "secret_key": "supersecretvalue"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["has_custom_keys"] is True
    assert body["masked_api_key"] == "PKTE…1234"
    assert "secret" not in str(body).lower() or "supersecretvalue" not in str(body)

    # one-sided keys are rejected
    assert (
        client.put(f"/api/models/{mid}/credentials", json={"api_key": "x"}).status_code
        == 400
    )

    # blank clears them
    r = client.put(
        f"/api/models/{mid}/credentials", json={"api_key": "", "secret_key": ""}
    )
    assert r.json()["has_custom_keys"] is False
