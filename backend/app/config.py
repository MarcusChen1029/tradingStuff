from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    data_source: Literal["fake", "alpaca"] = "fake"
    trading_mode: Literal["paper", "live"] = "paper"
    alpaca_api_key: str = ""
    alpaca_secret_key: str = ""
    alpaca_paper_endpoint: str = "https://paper-api.alpaca.markets"
    db_path: str = "data/trading.db"
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    # Re-register scheduler jobs for any models in 'live' status at startup,
    # so a backend restart doesn't leave live models stranded.
    rehydrate_on_startup: bool = True


settings = Settings()
