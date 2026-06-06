from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime


@dataclass
class Account:
    cash: float
    equity: float
    # Equity at the previous close, if the broker reports it. Lets us compute
    # an authoritative intraday (today) P&L. None when unknown (e.g. FakeBroker).
    last_equity: float | None = None


@dataclass
class Position:
    symbol: str
    qty: float
    avg_price: float
    # Live mark-to-market detail, populated when the broker reports it.
    current_price: float | None = None
    market_value: float | None = None
    unrealized_pl: float | None = None


@dataclass
class Clock:
    is_open: bool
    timestamp: datetime


@dataclass
class Fill:
    symbol: str
    side: str  # "buy" | "sell"
    qty: float
    price: float
    timestamp: datetime


class Broker(ABC):
    @abstractmethod
    def get_account(self) -> Account: ...

    @abstractmethod
    def get_position(self, symbol: str) -> Position | None: ...

    @abstractmethod
    def submit_order(
        self, symbol: str, side: str, qty: float, price: float | None = None
    ) -> Fill: ...

    @abstractmethod
    def get_clock(self) -> Clock: ...

    def list_fills(self, symbol: str, limit: int = 50) -> list[Fill]:
        """Recent fills for a symbol, newest first. Default: unsupported → [].
        Real brokers (Alpaca) override this to report the authoritative fill
        history straight from the broker."""
        return []

    def mark(self, symbol: str, price: float) -> None:
        """Update last price for mark-to-market. No-op for real brokers
        (Alpaca reports equity directly); overridden by FakeBroker."""
        return None
