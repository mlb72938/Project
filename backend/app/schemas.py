from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AssetType = Literal["stock", "etf", "crypto", "fund", "index", "fx", "futures", "other"]
Period = Literal["3mo", "6mo", "1y", "2y", "5y"]


# ---------- 認證 ----------
class RegisterIn(BaseModel):
    username: str = Field(min_length=3, max_length=50, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=72)
    email: str = Field(default="", max_length=200)


class LoginIn(BaseModel):
    username: str = Field(max_length=50)
    password: str = Field(max_length=72)


RiskProfile = Literal["conservative", "balanced", "aggressive"]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: str
    risk_profile: str
    created_at: datetime
    last_login_at: datetime | None


class UserUpdate(BaseModel):
    email: str | None = Field(default=None, max_length=200)
    risk_profile: RiskProfile | None = None


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    method: str
    path: str
    query: str
    body: dict | list | str | None
    status_code: int
    ip: str
    user_agent: str
    duration_ms: float
    created_at: datetime


# ---------- 商品 / 行情 ----------
class AssetCreate(BaseModel):
    symbol: str = Field(min_length=1, max_length=20, examples=["AAPL", "2330", "BTC-USD"])
    name: str = ""
    # 選填：類型由資料來源自動判斷，只有判斷不出來時才採用這個值
    asset_type: AssetType | None = None


class AssetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    symbol: str
    name: str
    asset_type: str
    asset_subtype: str = ""
    exchange: str = ""
    type_source: str = "user"
    currency: str
    data_source: str
    created_at: datetime
    updated_at: datetime | None
    last_close: float | None = None
    change_pct: float | None = None


class PriceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    date: date
    open: float
    high: float
    low: float
    close: float
    volume: int


# ---------- 分析 ----------
class Metrics(BaseModel):
    last_close: float
    period_return: float
    annualized_return: float
    annualized_volatility: float
    sharpe_ratio: float
    sortino_ratio: float
    calmar_ratio: float
    max_drawdown: float
    var_95: float = Field(description="單日 95% 歷史 VaR（報酬率）")
    beta: float | None = None


class IndicatorPoint(BaseModel):
    date: date
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float
    volume: float | None = None
    sma20: float | None = None
    sma60: float | None = None
    ema12: float | None = None
    ema26: float | None = None
    bb_upper: float | None = None
    bb_lower: float | None = None
    rsi14: float | None = None
    macd: float | None = None
    macd_signal: float | None = None
    macd_hist: float | None = None
    k: float | None = None
    d: float | None = None
    willr14: float | None = None
    atr14: float | None = None
    adx14: float | None = None
    plus_di: float | None = None
    minus_di: float | None = None
    cci20: float | None = None
    obv: float | None = None
    mfi14: float | None = None
    roc12: float | None = None
    bias20: float | None = None


class AnalysisOut(BaseModel):
    symbol: str
    period: str
    data_source: str
    metrics: Metrics
    signals: list[str]
    series: list[IndicatorPoint]


class CompareIn(BaseModel):
    symbols: list[str] = Field(min_length=2, max_length=8)
    period: Period = "1y"


class CompareOut(BaseModel):
    symbols: list[str]
    period: str
    normalized: list[dict]
    correlation: dict[str, dict[str, float]]
    metrics: dict[str, Metrics]


# ---------- 投資組合 ----------
class HoldingCreate(BaseModel):
    symbol: str = Field(min_length=1, max_length=20)
    quantity: float = Field(gt=0)
    avg_cost: float = Field(gt=0)
    note: str = Field(default="", max_length=200)


class HoldingUpdate(BaseModel):
    quantity: float | None = Field(default=None, gt=0)
    avg_cost: float | None = Field(default=None, gt=0)
    note: str | None = Field(default=None, max_length=200)


class HoldingOut(BaseModel):
    id: int
    symbol: str
    name: str
    quantity: float
    avg_cost: float
    note: str
    last_price: float | None
    market_value: float | None
    cost_basis: float
    unrealized_pnl: float | None
    unrealized_pnl_pct: float | None
    weight: float | None


class PortfolioSummary(BaseModel):
    total_cost: float
    total_value: float
    unrealized_pnl: float
    unrealized_pnl_pct: float
    annualized_volatility: float | None
    sharpe_ratio: float | None
    holdings: list[HoldingOut]


# ---------- 市場資訊 / 爬蟲 ----------
class NewsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    url: str
    title: str
    source: str
    summary: str
    category: str
    tag: str
    sentiment: float
    published_at: datetime | None


class MarketIndicatorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    symbol: str
    name: str
    category: str
    last: float
    change_1d: float | None
    change_1w: float | None
    change_1m: float | None
    change_3m: float | None
    change_ytd: float | None
    spark: list[float] | None
    data_source: str
    updated_at: datetime


class MarketOverview(BaseModel):
    updated_at: datetime | None
    highlights: list[str]
    yield_spread_10y_3m: float | None
    news_sentiment: float | None
    indicators: list[MarketIndicatorOut]


class ExpectationsOut(BaseModel):
    symbol: str
    data_source: str
    fetched_at: datetime
    data: dict


class CrawlRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job: str
    status: str
    items: int
    error: str
    started_at: datetime
    finished_at: datetime | None


# ---------- 多期間風險 ----------
class HorizonRisk(BaseModel):
    horizon: str
    label: str
    days: int
    total_return: float
    annualized_return: float | None
    volatility: float
    downside_volatility: float
    sharpe: float | None
    sortino: float | None
    max_drawdown: float
    calmar: float | None
    var_95: float
    cvar_95: float
    beta: float | None
    correlation: float | None
    win_rate: float | None
    best_day: float | None
    worst_day: float | None
    rr: str
    risk_level: str


class RollingPoint(BaseModel):
    date: date
    close: float | None
    vol: float | None
    sharpe: float | None
    drawdown: float | None
    beta: float | None = None


class RiskOut(BaseModel):
    symbol: str
    benchmark: str | None
    window: int
    rr: str | None
    risk_level: str | None
    horizons: list[HorizonRisk]
    rolling: list[RollingPoint]


# ---------- 綜合評價 ----------
class RatingFactor(BaseModel):
    key: str
    name: str
    score: float | None
    weight: float
    comment: str
    details: list[str]


class HorizonAdvice(BaseModel):
    key: str
    label: str
    score: float
    rating: str
    advice: str


class TradePlan(BaseModel):
    close: float
    support_20d: float
    resistance_20d: float
    support_60d: float
    resistance_60d: float
    atr: float | None
    atr_pct: float | None
    stop_loss: float | None
    stop_loss_pct: float | None
    max_position_pct: float | None
    target_price: float | None


class Confidence(BaseModel):
    value: float
    level: str
    notes: list[str]


class Scenario(BaseModel):
    horizon: str
    bear: float
    base: float
    bull: float
    band_pct: float
    prob_up: float | None
    median_return: float | None
    samples: int


class Suitability(BaseModel):
    profile: str
    rr: str | None
    suitable: bool | None
    max_weight: float
    message: str


class CheckItem(BaseModel):
    label: str
    ok: bool | None


class Checklist(BaseModel):
    entry: list[CheckItem]
    exit: list[CheckItem]
    entry_passed: int
    entry_known: int
    exit_triggered: list[str]


class ScorePoint(BaseModel):
    date: date
    score: float
    close: float


class RatingOut(BaseModel):
    symbol: str
    score: float
    rating: str
    rating_code: str
    confidence: Confidence
    scenarios: list[Scenario]
    suitability: Suitability
    checklist: Checklist
    history: list[ScorePoint]
    benchmark: str | None = None
    factors: list[RatingFactor]
    horizons: list[HorizonAdvice]
    strengths: list[str]
    risks: list[str]
    missing: list[str]
    plan: TradePlan
    disclaimer: str = "本評價由量化規則自動產生，僅供學習參考，不構成任何投資建議。"


# ---------- 效率前緣 / 資產配置 ----------
class OptimizeIn(BaseModel):
    symbols: list[str] = Field(
        default_factory=list, max_length=15, description="留空則使用目前持倉"
    )
    period: Literal["1y", "2y", "3y", "5y"] = "3y"
    max_weight: float = Field(default=1.0, ge=0.05, le=1.0, description="單一資產權重上限")


class FrontierPoint(BaseModel):
    ret: float
    vol: float
    sharpe: float | None = None


class AssetPoint(FrontierPoint):
    symbol: str


class PortfolioPoint(FrontierPoint):
    key: str
    name: str
    weights: dict[str, float]
    risk_contrib: dict[str, float]
    total_return: float
    max_drawdown: float


class OptimizeOut(BaseModel):
    symbols: list[str]
    period: str
    observations: int
    start: date
    end: date
    max_weight: float
    risk_free: float
    total_value: float | None
    assets: list[AssetPoint]
    frontier: list[FrontierPoint]
    cloud: list[FrontierPoint]
    portfolios: list[PortfolioPoint]
    backtest: list[dict]
    correlation: dict[str, dict[str, float]]
    advice: list[str]


# ---------- 營運 / 版本 / 告警 ----------
class VersionOut(BaseModel):
    version: str
    git_sha: str
    uptime_seconds: int


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    severity: str
    status: str
    summary: str
    description: str
    labels: dict
    starts_at: datetime | None
    ends_at: datetime | None
    received_at: datetime


class CrawlJobStatus(BaseModel):
    job: str
    last_status: str | None
    last_run: datetime | None
    last_success: datetime | None
    error: str


class SystemStatus(BaseModel):
    version: str
    git_sha: str
    uptime_seconds: int
    db_latency_ms: float
    market_data_provider: str
    crawl_jobs: list[CrawlJobStatus]
    active_alerts: list[AlertOut]
    notifications: list[str]
    grafana_url: str


# ---------- ETF ----------
class EtfHolding(BaseModel):
    symbol: str
    name: str
    weight: float


class TwDividend(BaseModel):
    ex_date: str
    pay_date: str | None = None
    amount: float | None = None


class TwEtfOut(BaseModel):
    """台股 ETF 官方資料（TWSE / TPEx）"""

    model_config = ConfigDict(from_attributes=True)

    code: str
    name: str
    market: str
    category: str
    index_name: str
    issuer: str
    manager: str
    inception_date: date | None
    listing_date: date | None
    has_foreign: bool | None
    units: float | None
    nav: float | None
    nav_estimate: float | None
    price: float | None
    premium_pct: float | None
    quote_date: date | None
    aum: float | None
    holders: int | None
    dividends: list[TwDividend]
    dividend_12m: float | None = None
    dividend_yield: float | None = None
    fetched_at: datetime


class EtfProfileOut(BaseModel):
    symbol: str
    name: str
    family: str
    category: str
    expense_ratio: float | None
    total_assets: float | None
    turnover: float | None
    holdings: list[EtfHolding]
    sector_weights: dict[str, float]
    asset_classes: dict[str, float]
    data_source: str
    fetched_at: datetime
    top10_weight: float | None
    top1_weight: float | None
    hhi_top10: float | None
    tw: TwEtfOut | None = None


class EtfCompareIn(BaseModel):
    symbols: list[str] = Field(min_length=2, max_length=5)
    period: Period = "1y"


class EtfCompareOut(BaseModel):
    symbols: list[str]
    period: str
    profiles: list[EtfProfileOut]
    overlap: dict[str, dict[str, float]]
    holdings: list[dict]
    sectors: list[dict]
    metrics: dict[str, Metrics]
    normalized: list[dict]
    correlation: dict[str, dict[str, float]]


class Exposure(BaseModel):
    symbol: str
    name: str
    value: float
    weight: float
    via: dict[str, float]


class LookthroughOut(BaseModel):
    total_value: float
    etf_value: float
    exposures: list[Exposure]
    overlaps: list[str]
