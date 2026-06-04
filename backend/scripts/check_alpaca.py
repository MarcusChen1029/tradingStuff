"""Connectivity check for Alpaca credentials. Places NO orders.

Run from backend/ with the venv active:
    .\.venv\Scripts\python.exe scripts\check_alpaca.py

Reads keys from .env via app.config.settings.
"""
from __future__ import annotations

from app.broker.alpaca_broker import AlpacaBroker
from app.config import settings
from app.data.alpaca_source import AlpacaDataSource


def main() -> None:
    if not settings.alpaca_api_key or not settings.alpaca_secret_key:
        print("No Alpaca keys found in .env (ALPACA_API_KEY / ALPACA_SECRET_KEY).")
        return

    print(f"data_source={settings.data_source}  trading_mode={settings.trading_mode}")

    # --- Trading API (account + clock): validates the keys, no orders placed ---
    broker = AlpacaBroker(
        settings.alpaca_api_key,
        settings.alpaca_secret_key,
        paper=settings.trading_mode == "paper",
    )
    try:
        acct = broker.get_account()
        print(f"[OK]  account: cash=${acct.cash:,.2f}  equity=${acct.equity:,.2f}")
    except Exception as e:  # noqa: BLE001
        print(f"[AUTH ERROR] {type(e).__name__}: {e}")
        print("  -> Check the key/secret and that this is a PAPER key.")
        return

    try:
        clock = broker.get_clock()
        print(f"[OK]  market clock: is_open={clock.is_open}  at {clock.timestamp}")
    except Exception as e:  # noqa: BLE001
        print(f"[CLOCK ERROR] {type(e).__name__}: {e}")

    # --- Market Data API (recent bars): may hit the free-plan feed restriction ---
    try:
        data = AlpacaDataSource(settings.alpaca_api_key, settings.alpaca_secret_key)
        bars = data.get_latest_bars("TSLA", "15Min", lookback=5)
        if len(bars):
            print(
                f"[OK]  data: {len(bars)} recent TSLA 15Min bars; "
                f"latest close={bars['close'].iloc[-1]:.2f}"
            )
        else:
            print("[WARN] data: 0 bars returned (market closed or delayed feed).")
    except Exception as e:  # noqa: BLE001
        print(f"[DATA ERROR] {type(e).__name__}: {e}")
        print("  -> Likely the free plan's SIP feed restriction on recent data;")
        print("     the data source may need to request the IEX feed explicitly.")
        return

    print("\nConnection looks good — you can train on real data and run the paper bot.")


if __name__ == "__main__":
    main()
