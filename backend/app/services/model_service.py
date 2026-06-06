from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable

from sqlalchemy.orm import Session

from app.backtest.engine import walk_forward_backtest
from app.db.models import BacktestResult, EquityPoint, LiveSession, Model, Trade, TrainingRun
from app.features.pipeline import build_features
from app.features.registry import default_features
from app.broker.base import Broker
from app.live.bot import LiveRunner, TickResult
from app.live.risk import RiskManager
from app.ml.model_store import load_model, save_model
from app.ml.target import build_labels
from app.ml.train import train_xgb
from app.services.events import log_event


def create_model(
    session: Session,
    *,
    name: str,
    ticker: str,
    bar_resolution: str,
    feature_config: dict | None = None,
    hyperparams: dict | None = None,
    risk_config: dict | None = None,
    threshold: float = 0.5,
    alpaca_api_key: str | None = None,
    alpaca_secret_key: str | None = None,
) -> Model:
    model = Model(
        name=name,
        ticker=ticker,
        bar_resolution=bar_resolution,
        feature_config=feature_config or {"enabled": default_features()},
        hyperparams=hyperparams or {},
        risk_config=risk_config or {},
        threshold=threshold,
        alpaca_api_key=alpaca_api_key or None,
        alpaca_secret_key=alpaca_secret_key or None,
        status="draft",
    )
    session.add(model)
    session.commit()
    return model


def set_credentials(
    session: Session,
    model_id: int,
    *,
    api_key: str | None,
    secret_key: str | None,
) -> Model:
    """Set (or clear, when blank) a model's per-account Alpaca credentials.
    Validation is the caller's responsibility (see deps.validate_credentials)."""
    model = session.get(Model, model_id)
    if model is None:
        raise ValueError(f"Model {model_id} not found")
    model.alpaca_api_key = (api_key or "").strip() or None
    model.alpaca_secret_key = (secret_key or "").strip() or None
    session.commit()
    return model


def enabled_features(model: Model) -> list[str]:
    return model.feature_config.get("enabled") or default_features()


def _persist_backtest_curve(session, model_id, res, max_points: int = 500) -> None:
    session.query(EquityPoint).filter_by(model_id=model_id, source="backtest").delete()
    eq, bench = res.equity, res.benchmark_equity
    step = max(1, len(eq) // max_points)
    for i in range(0, len(eq), step):
        session.add(
            EquityPoint(
                model_id=model_id,
                source="backtest",
                timestamp=eq.index[i].to_pydatetime(),
                equity=float(eq.iloc[i]),
                benchmark_equity=float(bench.iloc[i]),
            )
        )


def train_model(
    session: Session,
    model_id: int,
    data_source,
    *,
    history: int = 2000,
    n_splits: int = 5,
    slippage_bps: float = 2.0,
    base_dir: str = "data/models",
) -> TrainingRun:
    model = session.get(Model, model_id)
    if model is None:
        raise ValueError(f"Model {model_id} not found")

    version = model.current_version + 1
    run = TrainingRun(model_id=model.id, version=version, status="running")
    session.add(run)
    session.commit()

    try:
        bars = data_source.get_latest_bars(model.ticker, model.bar_resolution, history)
        enabled = enabled_features(model)
        res = walk_forward_backtest(
            bars,
            enabled,
            hyperparams=model.hyperparams,
            threshold=model.threshold,
            n_splits=n_splits,
            slippage_bps=slippage_bps,
            resolution=model.bar_resolution,
        )
        # Final model trained on all available data, for live trading.
        trained = train_xgb(
            build_features(bars, enabled),
            build_labels(bars),
            model.hyperparams,
            model.threshold,
        )
        path = save_model(
            trained,
            model.id,
            version,
            config={
                "features": enabled,
                "feature_names": trained.feature_names,
                "ticker": model.ticker,
                "resolution": model.bar_resolution,
                "hyperparams": model.hyperparams,
                "threshold": model.threshold,
            },
            base_dir=base_dir,
        )

        run.status = "finished"
        run.finished_at = datetime.now(timezone.utc)
        run.metrics = res.metrics
        session.add(
            BacktestResult(
                model_id=model.id,
                training_run_id=run.id,
                period_start=res.equity.index[0].to_pydatetime(),
                period_end=res.equity.index[-1].to_pydatetime(),
                total_return=res.metrics["total_return"],
                benchmark_return=res.metrics["benchmark_return"],
                sharpe=res.metrics["sharpe"],
                max_drawdown=res.metrics["max_drawdown"],
                win_rate=res.metrics["win_rate"],
                num_trades=res.metrics["num_trades"],
                costs_config={"slippage_bps": slippage_bps},
            )
        )
        _persist_backtest_curve(session, model.id, res)

        model.current_version = version
        model.model_path = path
        model.status = "trained"
        session.commit()
    except Exception as exc:  # noqa: BLE001 - we record then re-raise
        run.status = "failed"
        run.finished_at = datetime.now(timezone.utc)
        run.error = str(exc)[:500]
        session.commit()
        raise
    return run


def resolution_seconds(resolution: str) -> int:
    return int(resolution.replace("Min", "")) * 60


def rehydrate_live_bots(
    session: Session,
    *,
    manager,
    data_source,
    broker_factory: Callable[[Model], Broker],
    base_dir: str = "data/models",
) -> list[int]:
    """Re-register scheduler jobs for any models marked 'live' in the DB.
    Called at backend startup so a process restart doesn't leave live models
    stranded with a stale status but no running job. Each model gets its own
    broker via ``broker_factory`` so per-account credentials are honoured.
    Failures per-model are captured as events and the model is marked 'error'
    (the loop never aborts the whole startup). Returns the IDs rehydrated."""
    rehydrated: list[int] = []
    live_models = session.query(Model).filter(Model.status == "live").all()
    for model in live_models:
        try:
            trained = load_model(model.id, model.current_version, base_dir=base_dir)
        except Exception as exc:  # noqa: BLE001
            model.status = "error"
            log_event(
                session,
                type="rehydrate_failed",
                message=f"load_model failed: {exc}"[:500],
                level="error",
                model_id=model.id,
            )
            session.commit()
            continue
        try:
            broker = broker_factory(model)
            account = broker.get_account()
            risk = RiskManager(
                model.risk_config or {}, starting_equity=account.equity
            )
            runner = LiveRunner(
                model=trained,
                symbol=model.ticker,
                resolution=model.bar_resolution,
                data_source=data_source,
                broker=broker,
                risk=risk,
                enabled_features=enabled_features(model),
            )
            sess = (
                session.query(LiveSession)
                .filter_by(model_id=model.id, status="live")
                .order_by(LiveSession.id.desc())
                .first()
            )
            manager.start(
                model.id,
                runner,
                resolution_seconds(model.bar_resolution),
                live_session_id=sess.id if sess else None,
            )
            log_event(
                session,
                type="bot_rehydrated",
                message=f"Live bot re-registered after startup for {model.name}",
                level="info",
                model_id=model.id,
            )
            rehydrated.append(model.id)
        except Exception as exc:  # noqa: BLE001
            model.status = "error"
            log_event(
                session,
                type="rehydrate_failed",
                message=str(exc)[:500],
                level="error",
                model_id=model.id,
            )
            session.commit()
    session.commit()
    return rehydrated


def start_live(
    session: Session,
    model_id: int,
    *,
    manager,
    data_source,
    broker: Broker,
    interval_seconds: int | None = None,
    base_dir: str = "data/models",
    trading_mode: str = "paper",
) -> LiveSession:
    model = session.get(Model, model_id)
    if model is None:
        raise ValueError(f"Model {model_id} not found")
    if model.status not in ("trained", "paused", "stopped"):
        raise ValueError("Model must be trained before going live")

    trained = load_model(model.id, model.current_version, base_dir=base_dir)
    account = broker.get_account()
    risk = RiskManager(model.risk_config or {}, starting_equity=account.equity)
    runner = LiveRunner(
        model=trained,
        symbol=model.ticker,
        resolution=model.bar_resolution,
        data_source=data_source,
        broker=broker,
        risk=risk,
        enabled_features=enabled_features(model),
    )
    sess = LiveSession(
        model_id=model.id,
        status="live",
        starting_cash=account.equity,
        trading_mode=trading_mode,
    )
    session.add(sess)
    model.status = "live"
    session.commit()

    manager.start(
        model.id,
        runner,
        interval_seconds or resolution_seconds(model.bar_resolution),
        live_session_id=sess.id,
    )
    log_event(
        session,
        type="bot_started",
        message=f"Live bot started for {model.name}",
        model_id=model.id,
    )
    return sess


def stop_live(session: Session, model_id: int, *, manager) -> None:
    manager.stop(model_id)
    model = session.get(Model, model_id)
    if model:
        model.status = "stopped"
    sess = (
        session.query(LiveSession)
        .filter_by(model_id=model_id, status="live")
        .order_by(LiveSession.id.desc())
        .first()
    )
    if sess:
        sess.status = "stopped"
        sess.stopped_at = datetime.now(timezone.utc)
    session.commit()
    log_event(
        session,
        type="bot_stopped",
        message="Live bot stopped (kill switch)",
        model_id=model_id,
    )


def record_tick(
    session_factory,
    broadcaster,
    loop,
    model_id: int,
    result: TickResult,
    live_session_id: int | None = None,
) -> None:
    """App-level on_tick handler. Runs in the scheduler thread, so it opens its
    own session."""
    if result.action == "skip":
        return  # transient read failure — nothing to persist this tick
    s = session_factory()
    try:
        now = datetime.now(timezone.utc)
        s.add(
            EquityPoint(
                model_id=model_id,
                live_session_id=live_session_id,
                source="live",
                timestamp=now,
                equity=result.equity,
            )
        )
        if result.action in ("buy", "sell"):
            s.add(
                Trade(
                    model_id=model_id,
                    live_session_id=live_session_id,
                    source="live",
                    timestamp=now,
                    side=result.action,
                    qty=result.qty,
                    price=result.price,
                )
            )
        if result.action == "halt":
            model = s.get(Model, model_id)
            if model:
                model.status = "paused"
            log_event(
                s,
                type="risk_halt",
                message=result.reason or "risk halt",
                level="warning",
                model_id=model_id,
            )
        s.commit()
        if broadcaster is not None and loop is not None:
            broadcaster.publish_threadsafe(
                {
                    "type": "tick",
                    "model_id": model_id,
                    "action": result.action,
                    "qty": result.qty,
                    "price": result.price,
                    "equity": result.equity,
                    "target_position": result.target_position,
                    "reason": result.reason,
                },
                loop,
            )
    finally:
        s.close()
