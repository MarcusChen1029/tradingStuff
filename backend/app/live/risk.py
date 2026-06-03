from __future__ import annotations

from dataclasses import dataclass

from app.broker.base import Account, Position


@dataclass
class RiskDecision:
    target_qty: float
    halt: bool
    reason: str = ""


class RiskManager:
    def __init__(self, config: dict, starting_equity: float):
        self.max_position_pct: float = config.get("max_position_pct", 0.95)
        self.max_daily_loss: float | None = config.get("max_daily_loss")
        self.stop_loss_pct: float | None = config.get("stop_loss_pct")
        self.max_trades_per_day: int | None = config.get("max_trades_per_day")
        self.day_start_equity = starting_equity
        self.trades_today = 0
        self.halted = False

    def new_day(self, equity: float) -> None:
        self.day_start_equity = equity
        self.trades_today = 0
        self.halted = False

    def target_qty_for(self, price: float, equity: float) -> float:
        if price <= 0:
            return 0.0
        budget = equity * self.max_position_pct
        return float(int(budget // price))  # whole shares

    def check(
        self,
        target_position: int,
        price: float,
        account: Account,
        position: Position | None,
    ) -> RiskDecision:
        cur_qty = position.qty if position else 0.0

        if (
            self.max_daily_loss is not None
            and (self.day_start_equity - account.equity) >= self.max_daily_loss
        ):
            return RiskDecision(target_qty=0.0, halt=True, reason="max_daily_loss")

        if (
            self.stop_loss_pct is not None
            and position is not None
            and position.qty > 0
            and (price / position.avg_price - 1.0) <= -self.stop_loss_pct
        ):
            return RiskDecision(target_qty=0.0, halt=False, reason="stop_loss")

        if (
            self.max_trades_per_day is not None
            and self.trades_today >= self.max_trades_per_day
        ):
            return RiskDecision(
                target_qty=cur_qty, halt=False, reason="max_trades_reached"
            )

        if target_position == 0:
            return RiskDecision(target_qty=0.0, halt=False)
        return RiskDecision(
            target_qty=self.target_qty_for(price, account.equity), halt=False
        )
