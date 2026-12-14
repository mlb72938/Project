from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "dev-only-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "FinAnalyzer API"
    database_url: str = "postgresql+psycopg://finapp:finapp@localhost:5432/finapp"
    # yfinance：抓取 Yahoo Finance 真實資料；demo：產生可重現的模擬資料（離線開發 / 測試用）
    market_data_provider: str = "yfinance"
    # 分析師預期資料抓取失敗時，是否改用模擬資料。
    # 行情與 ETF 成分股不受此設定影響：查無代號一律拒絕，暫時抓不到則沿用快取。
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
    etf_refresh_hours: int = 24
    # 台股 ETF 官方資料（淨值、折溢價、受益人數、配息）的更新間隔
    tw_etf_refresh_hours: int = 6

    # 版本（Docker build 時以 build-arg 寫入）
    app_version: str = "dev"
    git_sha: str = "local"

    # 監控與告警：Alertmanager 以此 token 呼叫 /api/ops/alerts
    alert_webhook_token: str = ""
    # 系統狀態頁用來確認告警是否還在觸發；留空則只看資料庫的紀錄
    alertmanager_url: str = ""
    # 選用：收到告警時轉發到 Discord / Telegram
    alert_discord_webhook: str = ""
    alert_telegram_token: str = ""
    alert_telegram_chat_id: str = ""
    grafana_url: str = "/grafana/"


@lru_cache
def get_settings() -> Settings:
    return Settings()
