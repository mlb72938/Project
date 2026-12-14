from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.errors import stored_message
from app.i18n import localize, tk, tr

DISCLAIMER = tk("本評價由量化規則自動產生，僅供學習參考，不構成任何投資建議。")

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


class PasswordChangeIn(BaseModel):
    current_password: str = Field(max_length=72)
    new_password: str = Field(min_length=8, max_length=72)


RiskProfile = Literal["conservative", "balanced", "aggressive"]
BaseCurrency = Literal["TWD", "USD", "JPY", "EUR", "HKD"]  # 與 services.fx.BASE_CURRENCIES 一致


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: str
    risk_profile: str
    base_currency: str
    created_at: datetime
    last_login_at: datetime | None


class UserUpdate(BaseModel):
    email: str | None = Field(default=None, max_length=200)
    risk_profile: RiskProfile | None = None
    base_currency: BaseCurrency | None = None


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
    correlation_days: int  # 用幾個交易日的報酬計算：1 或 5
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
    """價格、市值、成本、損益為商品本身的幣別；*_base 為換算成基準幣別後的金額"""

    id: int
    symbol: str
    name: str
    quantity: float
    avg_cost: float
    note: str
    currency: str
    last_price: float | None
    market_value: float | None
    cost_basis: float
    unrealized_pnl: float | None
    unrealized_pnl_pct: float | None
    fx_rate: float | None  # 1 單位商品幣別 = 多少基準幣別；查不到匯率時為 None
    market_value_base: float | None
    cost_basis_base: float | None
    unrealized_pnl_base: float | None
    weight: float | None


class PortfolioSummary(BaseModel):
    base_currency: str
    fx_rates: dict[str, float]  # 例如 {"USD": 32.1}
    missing_fx: list[str]  # 查不到匯率的幣別（這些持倉不計入總值）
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

    @field_validator("name")
    @classmethod
    def _translate(cls, v: str) -> str:
        return tr(v)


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

    @field_validator("error")
    @classmethod
    def _translate(cls, v: str) -> str:
        return stored_message(v)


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
    ic: float | None = None  # 回測：此面向分數與未來 63 日報酬的跨商品 IC
    multiplier: float = 1.0  # 回測校準後的權重倍數（未通過顯著性檢定時為 1）


class RatingCalibrationOut(BaseModel):
    computed_at: str
    symbols: int
    weeks: int
    score_ic: dict[str, float | None]
    score_t: dict[str, float | None]
    reliable: bool
    adjusted: dict[str, float]
    note: str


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
    level_code: str = "medium"  # high / medium / low（前端依此上色，不依語言文字）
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


class SectorOut(BaseModel):
    key: str
    label: str
    profile: str  # 套用的產業門檻名稱
    source: str  # twse / yfinance / holdings / cache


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
    sector: SectorOut | None = None
    calibration: RatingCalibrationOut | None = None
    disclaimer: str = Field(default_factory=lambda: tr(DISCLAIMER))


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
    base_currency: str
    total_value: float | None
    assets: list[AssetPoint]
    frontier: list[FrontierPoint]
    cloud: list[FrontierPoint]
    portfolios: list[PortfolioPoint]
    backtest: list[dict]
    correlation: dict[str, dict[str, float]]
    correlation_days: int  # 用幾個交易日的報酬計算：1 或 5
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

    @field_validator("summary", "description")
    @classmethod
    def _translate(cls, v: str) -> str:
        return localize(v)


class CrawlJobStatus(BaseModel):
    job: str
    last_status: str | None
    last_run: datetime | None
    last_success: datetime | None
    error: str

    @field_validator("error")
    @classmethod
    def _translate(cls, v: str) -> str:
        return stored_message(v)[:300]


class DataQualityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    dataset: str
    rule: str
    severity: str
    subject: str
    message: str
    created_at: datetime

    @field_validator("message")
    @classmethod
    def _translate(cls, v: str) -> str:
        return stored_message(v)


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
    data_quality: list[DataQualityOut] = []  # 近 24 小時的資料驗證問題


# ---------- ETF ----------
class EtfHolding(BaseModel):
    symbol: str
    name: str
    weight: float  # 台股 ETF 以「股數 × 收盤價」換算；其他 ETF 為 Yahoo 前十大比例
    shares: int | None = None
    lots: float | None = None  # 張（台股，1 張 = 1,000 股）


class TwDividend(BaseModel):
    ex_date: str
    pay_date: str | None = None
    amount: float | None = None


class TwEtfOut(BaseModel):
    """台股 ETF 官方資料（TWSE / TPEx）"""

    model_config = ConfigDict(from_attributes=True)

    code: str
    name: str
    full_name: str = ""
    market: str
    category: str
    index_name: str
    issuer: str
    manager: str
    inception_date: date | None
    listing_date: date | None
    has_foreign: bool | None
    units: float | None
    units_change: float | None = None  # 當日申贖單位數（正 = 淨申購）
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
    # issuer = 投信公布的完整持股（股數）；yahoo = 前十大比例
    holdings_source: str = "yahoo"
    holdings_as_of: date | None = None


class EtfCompareIn(BaseModel):
    symbols: list[str] = Field(min_length=2, max_length=5)
    period: Period = "1y"


class EtfCompareOut(BaseModel):
    symbols: list[str]
    period: str
    profiles: list[EtfProfileOut]
    overlap: dict[str, dict[str, float]]
    common: dict[str, dict[str, int]] = {}  # 兩檔共同持有的成分股檔數
    # [{symbol, name, weights: {etf: 權重}, lots: {etf: 張數（投信完整持股才有）}, count}]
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
    base_currency: str
    total_value: float
    etf_value: float
    exposures: list[Exposure]
    overlaps: list[str]


class EtfFlowPoint(BaseModel):
    date: date
    units: float
    units_change: float | None
    lots_change: float | None  # 申贖張數（正 = 淨申購）
    amount: float | None  # 申贖金額 ≈ 單位數增減 × 淨值
    nav: float | None
    price: float | None
    premium_pct: float | None
    gap: bool


class EtfFlowsOut(BaseModel):
    code: str
    name: str
    points: list[EtfFlowPoint]
    lots_5d: float | None
    lots_20d: float | None
    units_lots: float | None  # 目前已發行張數


class EtfFlowRank(BaseModel):
    code: str
    symbol: str
    name: str
    date: date
    lots_change: float
    amount: float | None
    units_lots: float
    change_pct: float | None  # 申贖占已發行單位比例


class EtfHoldingRow(BaseModel):
    code: str
    symbol: str
    name: str
    kind: str
    unit: str
    shares: int
    lots: float | None
    prev_shares: int | None
    change: float | None
    passive_change: float | None
    active_change: float | None
    change_lots: float | None
    active_lots: float | None
    passive_lots: float | None
    close: float | None
    value: float | None
    weight: float | None
    status: str | None
    industry: str

    @field_validator("industry")
    @classmethod
    def _translate(cls, v: str) -> str:
        return tr(v)


class EtfIndustryRow(BaseModel):
    key: str
    label: str
    index: str | None
    weight: float
    prev_weight: float | None
    change: float | None

    @field_validator("label")
    @classmethod
    def _translate(cls, v: str) -> str:
        return tr(v)


class EtfHoldingsOut(BaseModel):
    code: str
    supported: bool
    note: str = ""

    @field_validator("note")
    @classmethod
    def _translate(cls, v: str) -> str:
        return tr(v)

    as_of: date | None = None
    base_as_of: date | None = None
    basis: str = ""
    source: str = ""
    total_units: float | None = None
    units_ratio: float | None = None
    stock_value: float | None = None
    aum: float | None = None  # 權重的分母：單位數 × 淨值
    rows: list[EtfHoldingRow] = []
    industries: list[EtfIndustryRow] = []


class EtfHolderOut(BaseModel):
    etf: str
    name: str
    weight: float | None
    shares: int | None = None
    lots: float | None = None
    active_lots: float | None = None
    as_of: date | None = None
    source: str = "yahoo"  # issuer = 投信持股張數；yahoo = 前十大比例


# ---------- 台股籌碼與除權息 ----------
class ChipPoint(BaseModel):
    date: date
    foreign_lots: float | None
    trust_lots: float | None
    dealer_lots: float | None
    total_lots: float | None
    margin_balance: int | None  # 張
    margin_change: int | None
    short_balance: int | None
    short_change: int | None


class ChipSummaryOut(BaseModel):
    as_of: date | None
    days: int
    foreign_lots: float | None
    trust_lots: float | None
    dealer_lots: float | None
    total_lots: float | None
    foreign_5d_lots: float | None
    trust_5d_lots: float | None
    foreign_streak: int
    trust_streak: int
    margin_balance: int | None
    margin_change_pct: float | None
    short_balance: int | None
    short_margin_ratio: float | None


class ChipsOut(BaseModel):
    code: str
    summary: ChipSummaryOut | None
    series: list[ChipPoint]


class ChipRankRow(BaseModel):
    code: str
    name: str
    market: str
    lots: float
    close: float | None
    amount: float | None


class ChipRankOut(BaseModel):
    by: str
    side: str
    dates: list[date]
    rows: list[ChipRankRow]


class DividendEventOut(BaseModel):
    code: str
    symbol: str
    name: str
    market: str
    ex_date: date
    kind: str
    cash_dividend: float | None
    stock_dividend: float | None
    # 投資組合：持有數量與預估可領金額（現金股利 × 持有股數，台幣）
    quantity: float | None = None
    est_cash: float | None = None
    source: str = ""  # holding / watchlist


# ---------- 主動式 ETF 經理人動向 ----------
class ActiveMoveEntry(BaseModel):
    etf: str
    etf_name: str
    lots: float  # 主動加減碼張數（已扣除申贖造成的被動增減）
    amount: float | None
    status: str  # new / increased / decreased / removed


class ActiveMoveRow(BaseModel):
    code: str
    symbol: str
    name: str
    industry: str
    buyers: list[ActiveMoveEntry]
    sellers: list[ActiveMoveEntry]
    net_lots: float
    net_amount: float

    @field_validator("industry")
    @classmethod
    def _translate(cls, v: str) -> str:
        return tr(v)


class ActiveEtfPeriod(BaseModel):
    code: str
    name: str
    as_of: date
    base_as_of: date


class ActiveMovesOut(BaseModel):
    etfs: list[ActiveEtfPeriod]
    buys: list[ActiveMoveRow]
    sells: list[ActiveMoveRow]
