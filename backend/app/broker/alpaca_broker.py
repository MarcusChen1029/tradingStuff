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
        last_equity = getattr(a, "last_equity", None)
        return Account(
            cash=float(a.cash),
            equity=float(a.equity),
            last_equity=float(last_equity) if last_equity is not None else None,
        )

    def get_position(self, symbol: str) -> Position | None:
        from alpaca.common.exceptions import APIError

        try:
            p = self._client.get_open_position(symbol)
        except APIError as e:
            # HTTP 404 (or the explicit message) means genuinely no open
            # position → flat. Anything else (auth, rate-limit, network) is an
            # error we must NOT silently treat as flat, or the bot could re-buy
            # on top of a real position. Re-raise so the caller skips the tick.
            if getattr(e, "status_code", None) == 404 or "does not exist" in str(e).lower():
                return None
            raise

        def _opt(attr: str) -> float | None:
            v = getattr(p, attr, None)
            return float(v) if v is not None else None

        return Position(
            symbol=symbol,
            qty=float(p.qty),
            avg_price=float(p.avg_entry_price),
            current_price=_opt("current_price"),
            market_value=_opt("market_value"),
            unrealized_pl=_opt("unrealized_pl"),
        )

    def list_fills(self, symbol: str, limit: int = 50) -> list[Fill]:
        """Authoritative fill history from Alpaca: recent closed orders for the
        symbol, mapped to Fills (newest first). This is the source of truth even
        when orders were placed out-of-band by another process."""
        from alpaca.trading.enums import QueryOrderStatus
        from alpaca.trading.requests import GetOrdersRequest

        try:
            orders = self._client.get_orders(
                GetOrdersRequest(
                    status=QueryOrderStatus.CLOSED,
                    symbols=[symbol],
                    limit=limit,
                    direction="desc",
                )
            )
        except Exception:
            return []

        fills: list[Fill] = []
        for o in orders:
            filled_qty = float(getattr(o, "filled_qty", 0) or 0)
            filled_price = getattr(o, "filled_avg_price", None)
            if filled_qty <= 0 or filled_price is None:
                continue  # skip unfilled / cancelled orders
            side = getattr(o.side, "value", str(o.side)).lower()
            ts = getattr(o, "filled_at", None) or getattr(o, "submitted_at", None)
            fills.append(
                Fill(
                    symbol=symbol,
                    side="buy" if side == "buy" else "sell",
                    qty=filled_qty,
                    price=float(filled_price),
                    timestamp=ts or datetime.now(timezone.utc),
                )
            )
        return fills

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
