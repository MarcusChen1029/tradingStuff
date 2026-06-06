from __future__ import annotations

from dataclasses import dataclass

from app.broker.base import Broker
from app.data.source import MarketDataSource
from app.features.pipeline import build_features
from app.live.risk import RiskManager
from app.ml.train import TrainedModel, decide_position, predict_proba_up


@dataclass
class TickResult:
    action: str  # "buy" | "sell" | "hold" | "halt"
    qty: float
    price: float
    equity: float
    target_position: int
    reason: str = ""


def run_tick(
    *,
    model,
    symbol: str,
    resolution: str,
    data_source: MarketDataSource,
    broker: Broker,
    risk: RiskManager,
    enabled_features: list[str],
    lookback: int = 250,
) -> TickResult:
    # Gather market + broker state. These are the network calls (data feed and
    # brokerage), so a transient failure here must NOT be interpreted as
    # "flat" or "no data" — that could trigger a wrong trade (e.g. re-buying on
    # top of an existing position). On any read failure we skip this tick and
    # try again on the next one; the model logic below still raises loudly.
    try:
        bars = data_source.get_latest_bars(symbol, resolution, lookback)
        price = float(bars["close"].iloc[-1])
        broker.mark(symbol, price)
        account = broker.get_account()
        position = broker.get_position(symbol)
    except Exception as exc:  # noqa: BLE001 - skip-and-retry on transient IO
        return TickResult("skip", 0.0, 0.0, 0.0, 0, f"tick skipped: {exc}"[:200])

    X = build_features(bars, enabled_features)
    prob = predict_proba_up(model, X)
    target_pos = int(decide_position(prob, model.threshold).iloc[-1])

    cur_qty = position.qty if position else 0.0

    decision = risk.check(target_pos, price, account, position)
    if decision.halt:
        if cur_qty > 0:
            broker.submit_order(symbol, "sell", cur_qty, price=price)
            risk.trades_today += 1
        risk.halted = True
        return TickResult(
            "halt", cur_qty, price, broker.get_account().equity, target_pos, decision.reason
        )

    delta = decision.target_qty - cur_qty
    if abs(delta) < 1e-9:
        return TickResult("hold", 0.0, price, account.equity, target_pos, decision.reason)

    side = "buy" if delta > 0 else "sell"
    broker.submit_order(symbol, side, abs(delta), price=price)
    risk.trades_today += 1
    return TickResult(
        side, abs(delta), price, broker.get_account().equity, target_pos, decision.reason
    )


@dataclass
class LiveRunner:
    model: TrainedModel
    symbol: str
    resolution: str
    data_source: MarketDataSource
    broker: Broker
    risk: RiskManager
    enabled_features: list[str]
    lookback: int = 250

    def tick(self) -> TickResult:
        return run_tick(
            model=self.model,
            symbol=self.symbol,
            resolution=self.resolution,
            data_source=self.data_source,
            broker=self.broker,
            risk=self.risk,
            enabled_features=self.enabled_features,
            lookback=self.lookback,
        )
