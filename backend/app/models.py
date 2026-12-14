from datetime import date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    email: Mapped[str] = mapped_column(String(200), default="")
    password_hash: Mapped[str] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # 風險屬性：conservative / balanced / aggressive（用於評價的適合度判斷）
    risk_profile: Mapped[str] = mapped_column(
        String(20), default="balanced", server_default="balanced"
    )
    # 投資組合的基準幣別（總值、權重、損益都換算成這個幣別）
    base_currency: Mapped[str] = mapped_column(String(3), default="TWD", server_default="TWD")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # 登入鎖定：連續輸錯 security.MAX_FAILED_LOGINS 次後鎖定一段時間
    failed_logins: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # 改密碼時間：之前簽發的 token 一律失效（其他裝置需要重新登入）
    password_changed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    watchlist: Mapped[list["WatchlistItem"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    holdings: Mapped[list["Holding"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Asset(Base):
    """金融商品目錄（所有使用者共用，行情快取也掛在這裡）"""

    __tablename__ = "assets"

    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    asset_type: Mapped[str] = mapped_column(String(20), default="stock")
    # 子類型（例如台股 ETF 的槓桿 / 反向 / 債券）、交易所、類型來源（auto / user / default）
    asset_subtype: Mapped[str] = mapped_column(String(40), default="", server_default="")
    exchange: Mapped[str] = mapped_column(String(60), default="", server_default="")
    type_source: Mapped[str] = mapped_column(String(10), default="user", server_default="user")
    currency: Mapped[str] = mapped_column(String(10), default="USD")
    data_source: Mapped[str] = mapped_column(String(20), default="")
    # 產業（評分依產業調整門檻）：sector 為 app/services/sector.py 的產業鍵，industry 為原始產業名稱
    sector: Mapped[str] = mapped_column(String(40), default="", server_default="")
    industry: Mapped[str] = mapped_column(String(100), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    prices: Mapped[list["PriceBar"]] = relationship(
        back_populates="asset", cascade="all, delete-orphan", order_by="PriceBar.date"
    )
    holdings: Mapped[list["Holding"]] = relationship(
        back_populates="asset", cascade="all, delete-orphan"
    )
    watchers: Mapped[list["WatchlistItem"]] = relationship(
        back_populates="asset", cascade="all, delete-orphan"
    )


class WatchlistItem(Base):
    """使用者的觀察清單"""

    __tablename__ = "watchlist_items"
    __table_args__ = (UniqueConstraint("user_id", "asset_id", name="uq_watch_user_asset"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped[User] = relationship(back_populates="watchlist")
    asset: Mapped[Asset] = relationship(back_populates="watchers")


class PriceBar(Base):
    """日K 價格資料（作為行情快取）"""

    __tablename__ = "price_bars"
    __table_args__ = (UniqueConstraint("asset_id", "date", name="uq_price_asset_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"), index=True)
    date: Mapped[date] = mapped_column(Date, index=True)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[int] = mapped_column(BigInteger, default=0)

    asset: Mapped[Asset] = relationship(back_populates="prices")


class Holding(Base):
    """投資組合持倉"""

    __tablename__ = "holdings"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"), index=True)
    quantity: Mapped[float] = mapped_column(Float)
    avg_cost: Mapped[float] = mapped_column(Float)
    note: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped[User] = relationship(back_populates="holdings")
    asset: Mapped[Asset] = relationship(back_populates="holdings")


class AuditLog(Base):
    """記錄每一筆 API 輸入（敏感欄位已遮蔽）"""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    username: Mapped[str] = mapped_column(String(50), default="")
    method: Mapped[str] = mapped_column(String(10))
    path: Mapped[str] = mapped_column(String(300))
    query: Mapped[str] = mapped_column(String(1000), default="")
    body: Mapped[dict | list | str | None] = mapped_column(JSON, nullable=True)
    status_code: Mapped[int] = mapped_column(Integer)
    ip: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(300), default="")
    duration_ms: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class NewsArticle(Base):
    """爬蟲抓到的新聞"""

    __tablename__ = "news_articles"

    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String(1000), unique=True)
    title: Mapped[str] = mapped_column(String(500))
    source: Mapped[str] = mapped_column(String(200), default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(20), index=True)  # market / industry / symbol
    tag: Mapped[str] = mapped_column(String(50), default="", index=True)
    sentiment: Mapped[float] = mapped_column(Float, default=0)
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MarketIndicator(Base):
    """市場概況：指數、利率、原物料、匯率、產業 ETF 的最新表現"""

    __tablename__ = "market_indicators"

    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    category: Mapped[str] = mapped_column(String(20), index=True)
    last: Mapped[float] = mapped_column(Float)
    # 漲跌幅（0.01 = 1%）；category 為 rate 時是差額，單位為百分點（0.01 = 1 個基點）
    change_1d: Mapped[float | None] = mapped_column(Float, nullable=True)
    change_1w: Mapped[float | None] = mapped_column(Float, nullable=True)
    change_1m: Mapped[float | None] = mapped_column(Float, nullable=True)
    change_3m: Mapped[float | None] = mapped_column(Float, nullable=True)
    change_ytd: Mapped[float | None] = mapped_column(Float, nullable=True)
    spark: Mapped[list | None] = mapped_column(JSON, nullable=True)
    data_source: Mapped[str] = mapped_column(String(20), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AnalystSnapshot(Base):
    """分析師預期（目標價、EPS 預估、評等…）快取"""

    __tablename__ = "analyst_snapshots"

    symbol: Mapped[str] = mapped_column(String(20), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON)
    data_source: Mapped[str] = mapped_column(String(20), default="")
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CrawlRun(Base):
    """爬蟲執行紀錄（可觀測性）"""

    __tablename__ = "crawl_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    job: Mapped[str] = mapped_column(String(50), index=True)
    status: Mapped[str] = mapped_column(String(20), default="running")
    items: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EtfProfile(Base):
    """ETF 基本資料與成分股（由爬蟲 / 首次查詢時抓取）"""

    __tablename__ = "etf_profiles"

    symbol: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    family: Mapped[str] = mapped_column(String(200), default="")
    category: Mapped[str] = mapped_column(String(100), default="")
    expense_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_assets: Mapped[float | None] = mapped_column(Float, nullable=True)
    turnover: Mapped[float | None] = mapped_column(Float, nullable=True)
    holdings: Mapped[list] = mapped_column(JSON, default=list)  # [{symbol, name, weight}]
    sector_weights: Mapped[dict] = mapped_column(JSON, default=dict)
    asset_classes: Mapped[dict] = mapped_column(JSON, default=dict)
    data_source: Mapped[str] = mapped_column(String(20), default="")
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TwEtfInfo(Base):
    """台股 ETF 官方資料（TWSE OpenAPI、ETF e添富、MIS 淨值、ETF 分配收益），上市與上櫃皆有。"""

    __tablename__ = "tw_etf_info"

    code: Mapped[str] = mapped_column(String(10), primary_key=True)  # 0050、00679B
    symbol: Mapped[str] = mapped_column(String(20), index=True)  # 0050.TW、00679B.TWO
    market: Mapped[str] = mapped_column(String(10), default="")  # TWSE / TPEx
    name: Mapped[str] = mapped_column(String(200), default="")  # 交易簡稱，例如「元大台灣50」
    full_name: Mapped[str] = mapped_column(String(300), default="", server_default="")  # 法定全名
    category: Mapped[str] = mapped_column(String(100), default="")  # 官方「基金類型」
    index_name: Mapped[str] = mapped_column(String(200), default="")
    issuer: Mapped[str] = mapped_column(String(200), default="")
    manager: Mapped[str] = mapped_column(String(100), default="")
    inception_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    listing_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    has_foreign: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    units: Mapped[float | None] = mapped_column(Float, nullable=True)  # 已發行受益權單位數
    # 與前一營業日相比的單位數增減（正 = 淨申購、負 = 淨買回；1 張 = 1,000 單位）
    units_change: Mapped[float | None] = mapped_column(Float, nullable=True)
    nav: Mapped[float | None] = mapped_column(Float, nullable=True)  # 前一營業日淨值
    nav_estimate: Mapped[float | None] = mapped_column(Float, nullable=True)  # 盤中預估淨值
    price: Mapped[float | None] = mapped_column(Float, nullable=True)
    premium_pct: Mapped[float | None] = mapped_column(Float, nullable=True)  # 折溢價（%）
    quote_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    aum: Mapped[float | None] = mapped_column(Float, nullable=True)  # 規模（新台幣）= 單位數 × 淨值
    holders: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 受益人數
    dividends: Mapped[list] = mapped_column(JSON, default=list)  # [{ex_date, pay_date, amount}]
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TwEtfFlow(Base):
    """台股 ETF 每日申贖：已發行單位數與增減（MIS all_etf.txt 只提供當天，歷史由此表累積）"""

    __tablename__ = "tw_etf_flows"

    code: Mapped[str] = mapped_column(String(10), primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    units: Mapped[float] = mapped_column(Float)
    units_change: Mapped[float | None] = mapped_column(Float, nullable=True)
    nav: Mapped[float | None] = mapped_column(Float, nullable=True)
    price: Mapped[float | None] = mapped_column(Float, nullable=True)
    premium_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    # mis = 官方增減欄位；diff = 以前一筆單位數相減推得
    source: Mapped[str] = mapped_column(String(10), default="mis")
    # 與前一筆之間有漏抓的營業日（此時 units_change 只代表當天，不含漏抓那幾天）
    gap: Mapped[bool] = mapped_column(Boolean, default=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TwSecurity(Base):
    """台股上市櫃證券：交易簡稱、收盤價、產業別（TWSE / TPEx OpenAPI）"""

    __tablename__ = "tw_securities"

    code: Mapped[str] = mapped_column(String(10), primary_key=True)  # 2330、00679B
    market: Mapped[str] = mapped_column(String(10), default="")  # TWSE / TPEx
    name: Mapped[str] = mapped_column(String(100), default="")  # 交易簡稱
    full_name: Mapped[str] = mapped_column(String(300), default="")
    industry_code: Mapped[str] = mapped_column(String(4), default="")  # 官方產業別代碼，例如 24
    close: Mapped[float | None] = mapped_column(Float, nullable=True)
    quote_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TwIndustryIndex(Base):
    """TWSE 產業類股指數每日收盤（產業趨勢評分用）"""

    __tablename__ = "tw_industry_index"

    name: Mapped[str] = mapped_column(String(50), primary_key=True)  # 半導體類指數
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    close: Mapped[float] = mapped_column(Float)


class EtfHoldingSnapshot(Base):
    """台股 ETF 某一天的完整持股（投信官網公布的股數，不是比例）"""

    __tablename__ = "etf_holding_snapshots"
    __table_args__ = (UniqueConstraint("code", "as_of", name="uq_etf_holding_snapshot"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(10), index=True)
    as_of: Mapped[date] = mapped_column(Date)
    # fund = 投信公布的全基金持股；pcf = 由申購買回清單（每個申購基數）推算
    basis: Mapped[str] = mapped_column(String(10), default="fund")
    source: Mapped[str] = mapped_column(String(20), default="")  # 投信轉接器代號
    total_units: Mapped[float | None] = mapped_column(Float, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    lines: Mapped[list["EtfHoldingLine"]] = relationship(
        back_populates="snapshot", cascade="all, delete-orphan"
    )


class EtfHoldingLine(Base):
    __tablename__ = "etf_holding_lines"

    snapshot_id: Mapped[int] = mapped_column(
        ForeignKey("etf_holding_snapshots.id", ondelete="CASCADE"), primary_key=True
    )
    # 台股為代號（2330）；國外股票為投信代碼（AAPL UQ）；期貨含月份（TX 202612）
    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    # stock = 股票（股數）；future = 期貨（口數）；bond = 債券（面額）
    kind: Mapped[str] = mapped_column(String(10), default="stock")
    shares: Mapped[int] = mapped_column(BigInteger)
    amount: Mapped[float | None] = mapped_column(Float, nullable=True)  # 投信揭露的市值（若有）

    snapshot: Mapped[EtfHoldingSnapshot] = relationship(back_populates="lines")


class DataQualityIssue(Base):
    """爬蟲資料驗證結果：error 會阻擋寫入（保留舊資料），warning 照常寫入但記錄下來"""

    __tablename__ = "data_quality_issues"

    id: Mapped[int] = mapped_column(primary_key=True)
    dataset: Mapped[str] = mapped_column(String(30), index=True)
    rule: Mapped[str] = mapped_column(String(50))
    severity: Mapped[str] = mapped_column(String(10))  # error / warning
    subject: Mapped[str] = mapped_column(String(50), default="")
    message: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class TwChip(Base):
    """台股每日籌碼：三大法人買賣超（股數）與融資融券餘額（張）。

    上市來自 TWSE T86 / MI_MARGN（可指定日期，能回補）；上櫃來自 TPEx OpenAPI（只有最新一天）。
    法人與資券分開公布（資券較晚），尚未公布的欄位為 None，下次爬蟲補上。
    """

    __tablename__ = "tw_chips"

    code: Mapped[str] = mapped_column(String(12), primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True, index=True)
    market: Mapped[str] = mapped_column(String(8), default="TWSE")
    foreign_net: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True
    )  # 外資（含陸資、外資自營商）
    trust_net: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # 投信
    dealer_net: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True
    )  # 自營商（自行買賣＋避險）
    total_net: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # 三大法人合計
    margin_balance: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # 融資餘額（張）
    margin_change: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    short_balance: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # 融券餘額（張）
    short_change: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class TwDividendEvent(Base):
    """台股除權息預告（上市 TWT48U、上櫃 tpex_exright_prepost），含 ETF 收益分配"""

    __tablename__ = "tw_dividend_events"

    code: Mapped[str] = mapped_column(String(12), primary_key=True)
    ex_date: Mapped[date] = mapped_column(Date, primary_key=True, index=True)
    kind: Mapped[str] = mapped_column(String(4), primary_key=True)  # 息 / 權 / 權息
    name: Mapped[str] = mapped_column(String(100), default="")
    market: Mapped[str] = mapped_column(String(8), default="TWSE")
    cash_dividend: Mapped[float | None] = mapped_column(
        Float, nullable=True
    )  # 每股（單位）現金，未公告為 None
    stock_dividend: Mapped[float | None] = mapped_column(Float, nullable=True)  # 每股配股（股）
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class RatingCalibration(Base):
    """評分回測結果（每週重算）：各面向分數與未來報酬的排序相關（IC）"""

    __tablename__ = "rating_calibration"

    factor: Mapped[str] = mapped_column(String(20), primary_key=True)  # trend / ... / score
    horizon: Mapped[int] = mapped_column(Integer, primary_key=True)  # 未來報酬天數：21 / 63
    ic: Mapped[float | None] = mapped_column(Float, nullable=True)
    t_stat: Mapped[float | None] = mapped_column(Float, nullable=True)
    weeks: Mapped[int] = mapped_column(Integer, default=0)
    samples: Mapped[int] = mapped_column(Integer, default=0)
    symbols: Mapped[int] = mapped_column(Integer, default=0)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Alert(Base):
    """Alertmanager 送來的告警（firing / resolved）"""

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(100))
    severity: Mapped[str] = mapped_column(String(20), default="warning")
    status: Mapped[str] = mapped_column(String(20), index=True)  # firing / resolved
    summary: Mapped[str] = mapped_column(String(500), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    labels: Mapped[dict] = mapped_column(JSON, default=dict)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
