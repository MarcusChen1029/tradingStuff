from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    data_source: str = "fake"          # "fake" | "alpaca"
    trading_mode: str = "paper"        # "paper" | "live"
    alpaca_api_key: str = ""
    alpaca_secret_key: str = ""
    alpaca_paper_endpoint: str = "https://paper-api.alpaca.markets"
    db_path: str = "data/trading.db"


settings = Settings()
