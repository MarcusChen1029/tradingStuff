from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.backtest.engine import walk_forward_backtest
from app.db.models import BacktestResult, EquityPoint, Model, TrainingRun
from app.features.pipeline import build_features
from app.features.registry import default_features
from app.ml.model_store import save_model
from app.ml.target import build_labels
from app.ml.train import train_xgb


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
) -> Model:
    model = Model(
        name=name,
        ticker=ticker,
        bar_resolution=bar_resolution,
        feature_config=feature_config or {"enabled": default_features()},
        hyperparams=hyperparams or {},
        risk_config=risk_config or {},
        threshold=threshold,
        status="draft",
    )
    session.add(model)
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
