from __future__ import annotations

from functools import lru_cache

from app.api.broadcaster import Broadcaster
from app.config import settings
from app.db.session import SessionLocal

broadcaster = Broadcaster()
_loop_holder: dict = {"loop": None}


def set_loop(loop) -> None:
    _loop_holder["loop"] = loop


def get_broadcaster() -> Broadcaster:
    return broadcaster


def get_session():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


@lru_cache
def get_data_source():
    if settings.data_source == "alpaca":
        from app.data.alpaca_source import AlpacaDataSource

        return AlpacaDataSource(settings.alpaca_api_key, settings.alpaca_secret_key)
    from app.data.fake_source import FakeDataSource

    return FakeDataSource(seed=1)


@lru_cache
def _alpaca_broker(api_key: str, secret_key: str, paper: bool):
    from app.broker.alpaca_broker import AlpacaBroker

    return AlpacaBroker(api_key, secret_key, paper=paper)


@lru_cache
def get_broker():
    if settings.data_source == "alpaca":
        return _alpaca_broker(
            settings.alpaca_api_key,
            settings.alpaca_secret_key,
            settings.trading_mode == "paper",
        )
    from app.broker.fake_broker import FakeBroker

    return FakeBroker(cash=100000.0)


def broker_for_credentials(api_key: str | None = None, secret_key: str | None = None):
    """Return the broker for the given per-model credentials, falling back to
    the global settings keys when a field is blank. In fake mode the shared
    FakeBroker is always used (credentials are irrelevant). Cached per key so we
    don't spin up a new TradingClient on every request."""
    if settings.data_source != "alpaca":
        return get_broker()
    key = api_key or settings.alpaca_api_key
    secret = secret_key or settings.alpaca_secret_key
    return _alpaca_broker(key, secret, settings.trading_mode == "paper")


def get_broker_factory():
    """FastAPI dependency returning a resolver ``f(model) -> Broker`` that picks
    the model's own credentials. Exposed as a dependency so tests can override
    it with a stub broker."""

    def factory(model):
        return broker_for_credentials(
            getattr(model, "alpaca_api_key", None),
            getattr(model, "alpaca_secret_key", None),
        )

    return factory


def validate_credentials(api_key: str, secret_key: str) -> str | None:
    """Verify credentials by hitting the broker. Returns an error string on
    failure, or None on success. No-op (None) in fake mode."""
    if settings.data_source != "alpaca":
        return None
    from app.broker.alpaca_broker import AlpacaBroker

    try:
        AlpacaBroker(
            api_key, secret_key, paper=settings.trading_mode == "paper"
        ).get_account()
        return None
    except Exception as exc:  # noqa: BLE001
        return str(exc)


@lru_cache
def get_manager():
    from functools import partial

    from app.live.manager import LiveManager
    from app.live.scheduler import ApschedulerJobScheduler
    from app.services.model_service import record_tick

    def _on_tick(model_id, result, live_session_id):
        record_tick(
            SessionLocal, broadcaster, _loop_holder["loop"], model_id, result, live_session_id
        )

    return LiveManager(ApschedulerJobScheduler(), on_tick=_on_tick)
