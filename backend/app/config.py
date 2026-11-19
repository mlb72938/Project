from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "dev-only-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "FinAnalyzer API"
    database_url: str = "postgresql+psycopg://finapp:finapp@localhost:5432/finapp"
    # yfinance：抓取 Yahoo Finance 真實資料；demo：產生可重現的模擬資料（離線開發 / 測試用）
    market_data_provider: str = "yfinance"
    # 若真實資料抓取失敗，是否自動改用模擬資料
    fallback_to_demo: bool = True
    risk_free_rate: float = 0.015
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:8080"]

    # 認證
    secret_key: str = DEV_SECRET
    access_token_expire_minutes: int = 60 * 12

    # 爬蟲
    crawl_interval_minutes: int = 30
    crawl_timeout_seconds: float = 15.0
    news_retention_days: int = 30
    crawler_user_agent: str = "FinAnalyzerBot/0.1 (educational project)"


@lru_cache
def get_settings() -> Settings:
    return Settings()
