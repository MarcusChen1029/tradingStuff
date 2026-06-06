from __future__ import annotations

from datetime import datetime, timezone

from app.broker.base import Account, Broker, Clock, Fill, Position


class FakeBroker(Broker):
    def __init__(
        self, cash: float = 100000.0, slippage_bps: float = 2.0, is_open: bool = True
    ):
        self._cash = cash
        self._start_equity = cash
        self._positions: dict[str, Position] = {}
        self._last: dict[str, float] = {}
        self._fills: list[Fill] = []
        self._slip = slippage_bps / 1e4
        self._is_open = is_open

    def set_open(self, is_open: bool) -> None:
        self._is_open = is_open

    def mark(self, symbol: str, price: float) -> None:
        self._last[symbol] = price

    def get_clock(self) -> Clock:
        return Clock(is_open=self._is_open, timestamp=datetime.now(timezone.utc))

    def get_account(self) -> Account:
        holdings = sum(
            p.qty * self._last.get(s, p.avg_price) for s, p in self._positions.items()
        )
        return Account(
            cash=self._cash,
            equity=self._cash + holdings,
            last_equity=self._start_equity,
        )

    def get_position(self, symbol: str) -> Position | None:
        pos = self._positions.get(symbol)
        if pos is None:
            return None
        price = self._last.get(symbol, pos.avg_price)
        return Position(
            symbol=pos.symbol,
            qty=pos.qty,
            avg_price=pos.avg_price,
            current_price=price,
            market_value=pos.qty * price,
            unrealized_pl=(price - pos.avg_price) * pos.qty,
        )

    def list_fills(self, symbol: str, limit: int = 50) -> list[Fill]:
        return [f for f in reversed(self._fills) if f.symbol == symbol][:limit]

    def submit_order(
        self, symbol: str, side: str, qty: float, price: float | None = None
    ) -> Fill:
        if price is None:
            raise ValueError("FakeBroker requires an explicit fill price")
        fill_price = price * (1 + self._slip) if side == "buy" else price * (1 - self._slip)
        self._last[symbol] = price
        pos = self._positions.get(symbol)
        if side == "buy":
            self._cash -= fill_price * qty
            if pos:
                total = pos.qty + qty
                avg = (pos.avg_price * pos.qty + fill_price * qty) / total
                self._positions[symbol] = Position(symbol, total, avg)
            else:
                self._positions[symbol] = Position(symbol, qty, fill_price)
        else:  # sell
            self._cash += fill_price * qty
            if pos:
                remaining = pos.qty - qty
                if remaining <= 1e-9:
                    self._positions.pop(symbol, None)
                else:
                    self._positions[symbol] = Position(symbol, remaining, pos.avg_price)
        fill = Fill(symbol, side, qty, fill_price, datetime.now(timezone.utc))
        self._fills.append(fill)
        return fill
