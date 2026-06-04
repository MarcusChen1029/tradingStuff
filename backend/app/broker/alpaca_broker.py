from __future__ import annotations

from datetime import datetime, timezone

from app.broker.base import Account, Broker, Clock, Fill, Position


class AlpacaBroker(Broker):
    def __init__(self, api_key: str, secret_key: str, paper: bool = True, client=None):
        if client is None:
            from alpaca.trading.client import TradingClient

            client = TradingClient(api_key, secret_key, paper=paper)
        self._client = client

    def get_account(self) -> Account:
        a = self._client.get_account()
        return Account(cash=float(a.cash), equity=float(a.equity))

    def get_position(self, symbol: str) -> Position | None:
        try:
            p = self._client.get_open_position(symbol)
        except Exception:
            return None
        return Position(symbol=symbol, qty=float(p.qty), avg_price=float(p.avg_entry_price))

    def submit_order(
        self, symbol: str, side: str, qty: float, price: float | None = None
    ) -> Fill:
        from alpaca.trading.enums import OrderSide, TimeInForce
        from alpaca.trading.requests import MarketOrderRequest

        order = self._client.submit_order(
            MarketOrderRequest(
                symbol=symbol,
                qty=qty,
                side=OrderSide.BUY if side == "buy" else OrderSide.SELL,
                time_in_force=TimeInForce.DAY,
            )
        )
        fill_price = float(getattr(order, "filled_avg_price", None) or price or 0.0)
        return Fill(symbol, side, qty, fill_price, datetime.now(timezone.utc))

    def get_clock(self) -> Clock:
        c = self._client.get_clock()
        return Clock(is_open=bool(c.is_open), timestamp=c.timestamp)
