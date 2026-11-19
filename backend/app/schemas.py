from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AssetType = Literal["stock", "etf", "crypto", "fund", "index", "other"]
Period = Literal["3mo", "6mo", "1y", "2y", "5y"]


class AssetCreate(BaseModel):
    symbol: str = Field(min_length=1, max_length=20, examples=["AAPL", "2330.TW", "BTC-USD"])
    name: str = ""
    asset_type: AssetType = "stock"


class AssetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    symbol: str
    name: str
    asset_type: str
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


class Metrics(BaseModel):
    last_close: float
    period_return: float
    annualized_return: float
    annualized_volatility: float
    sharpe_ratio: float
    max_drawdown: float
    var_95: float = Field(description="單日 95% 歷史 VaR（報酬率）")
    beta: float | None = None


class IndicatorPoint(BaseModel):
    date: date
    close: float
    sma20: float | None
    sma60: float | None
    bb_upper: float | None
    bb_lower: float | None
    rsi14: float | None
    macd: float | None
    macd_signal: float | None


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


class HoldingCreate(BaseModel):
    symbol: str
    quantity: float = Field(gt=0)
    avg_cost: float = Field(gt=0)
    note: str = ""


class HoldingUpdate(BaseModel):
    quantity: float | None = Field(default=None, gt=0)
    avg_cost: float | None = Field(default=None, gt=0)
    note: str | None = None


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
