from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime


@dataclass
class Account:
    cash: float
    equity: float


@dataclass
class Position:
    symbol: str
    qty: float
    avg_price: float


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

    def mark(self, symbol: str, price: float) -> None:
        """Update last price for mark-to-market. No-op for real brokers
        (Alpaca reports equity directly); overridden by FakeBroker."""
        return None
