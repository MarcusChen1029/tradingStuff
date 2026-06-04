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
def get_broker():
    if settings.data_source == "alpaca":
        from app.broker.alpaca_broker import AlpacaBroker

        return AlpacaBroker(
            settings.alpaca_api_key,
            settings.alpaca_secret_key,
            paper=settings.trading_mode == "paper",
        )
    from app.broker.fake_broker import FakeBroker

    return FakeBroker(cash=100000.0)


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
