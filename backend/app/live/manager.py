from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timezone
from typing import Callable, Protocol

from app.live.bot import LiveRunner, TickResult


class JobScheduler(Protocol):
    def add_job(self, job_id: str, func: Callable[[], None], seconds: int) -> None: ...
    def pause_job(self, job_id: str) -> None: ...
    def resume_job(self, job_id: str) -> None: ...
    def remove_job(self, job_id: str) -> None: ...
    def has_job(self, job_id: str) -> bool: ...


@dataclass
class ManagedBot:
    runner: LiveRunner
    status: str
    interval_seconds: int
    _last_date: date | None = None
    live_session_id: int | None = None


class LiveManager:
    def __init__(
        self,
        scheduler: JobScheduler,
        on_tick: Callable[[int, TickResult, int | None], None] | None = None,
    ):
        self.scheduler = scheduler
        self._bots: dict[int, ManagedBot] = {}
        self._on_tick = on_tick

    @staticmethod
    def _job_id(model_id: int) -> str:
        return f"model-{model_id}"

    def start(
        self,
        model_id: int,
        runner: LiveRunner,
        interval_seconds: int,
        live_session_id: int | None = None,
    ) -> None:
        self._bots[model_id] = ManagedBot(
            runner, "live", interval_seconds, live_session_id=live_session_id
        )
        self.scheduler.add_job(
            self._job_id(model_id), lambda: self._tick(model_id), interval_seconds
        )

    def _tick(self, model_id: int) -> None:
        bot = self._bots.get(model_id)
        if not bot or bot.status != "live":
            return
        clock = bot.runner.broker.get_clock()
        if not clock.is_open:
            return
        today = clock.timestamp.astimezone(timezone.utc).date()
        if bot._last_date is not None and bot._last_date != today:
            bot.runner.risk.new_day(bot.runner.broker.get_account().equity)
        bot._last_date = today
        try:
            result = bot.runner.tick()
        except Exception:
            bot.status = "error"
            self.scheduler.pause_job(self._job_id(model_id))
            raise
        if bot.runner.risk.halted:
            bot.status = "paused"
            self.scheduler.pause_job(self._job_id(model_id))
        if self._on_tick:
            self._on_tick(model_id, result, bot.live_session_id)

    def tick_now(self, model_id: int) -> None:
        self._tick(model_id)

    def pause(self, model_id: int) -> None:
        bot = self._bots.get(model_id)
        if bot:
            bot.status = "paused"
            self.scheduler.pause_job(self._job_id(model_id))

    def resume(self, model_id: int) -> None:
        bot = self._bots.get(model_id)
        if bot:
            bot.status = "live"
            bot.runner.risk.halted = False
            self.scheduler.resume_job(self._job_id(model_id))

    def stop(self, model_id: int) -> None:
        bot = self._bots.get(model_id)
        if not bot:
            return
        runner = bot.runner
        pos = runner.broker.get_position(runner.symbol)
        if pos and pos.qty > 0:
            bars = runner.data_source.get_latest_bars(runner.symbol, runner.resolution, 2)
            runner.broker.submit_order(
                runner.symbol, "sell", pos.qty, price=float(bars["close"].iloc[-1])
            )
        bot.status = "stopped"
        if self.scheduler.has_job(self._job_id(model_id)):
            self.scheduler.remove_job(self._job_id(model_id))

    def status(self, model_id: int) -> str | None:
        bot = self._bots.get(model_id)
        return bot.status if bot else None
