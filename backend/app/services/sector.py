"""產業分類、各產業的評分門檻，以及產業趨勢（產業相對大盤的強弱）。

- 台股：TWSE / TPEx 官方產業別（tw_securities.industry_code），趨勢用 TWSE 產業類股指數
- 美股：yfinance info 的 sector / industry，趨勢用 SPDR 類股 ETF（市場概況已在抓）
- ETF：台股 ETF 依持股張數換算的產業曝險；美股 ETF 依 Yahoo 的產業配置

門檻是起始值，之後依回測（python -m app.tools.rating_backtest）校準。
"""

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.i18n import tk
from app.models import Asset, EtfProfile, MarketIndicator, TwSecurity

SECTOR_LABEL = {
    "default": tk("一般"),
    "technology": tk("科技"),
    "communication": tk("通訊服務"),
    "financials": tk("金融"),
    "real_estate": tk("不動產"),
    "utilities": tk("公用事業"),
    "energy": tk("能源"),
    "materials": tk("原物料"),
    "industrials": tk("工業"),
    "consumer_cyclical": tk("非必需消費"),
    "consumer_defensive": tk("必需消費"),
    "healthcare": tk("醫療保健"),
}

YF_SECTOR = {
    "Technology": "technology",
    "Communication Services": "communication",
    "Financial Services": "financials",
    "Real Estate": "real_estate",
    "Utilities": "utilities",
    "Energy": "energy",
    "Basic Materials": "materials",
    "Industrials": "industrials",
    "Consumer Cyclical": "consumer_cyclical",
    "Consumer Defensive": "consumer_defensive",
    "Healthcare": "healthcare",
}

# Yahoo ETF 產業配置的鍵（etf_profiles.sector_weights）
YAHOO_ETF_SECTOR = {
    "technology": "technology",
    "communication_services": "communication",
    "financial_services": "financials",
    "realestate": "real_estate",
    "utilities": "utilities",
    "energy": "energy",
    "basic_materials": "materials",
    "industrials": "industrials",
    "consumer_cyclical": "consumer_cyclical",
    "consumer_defensive": "consumer_defensive",
    "healthcare": "healthcare",
}

US_SECTOR_ETF = {
    "technology": "XLK",
    "communication": "XLC",
    "consumer_cyclical": "XLY",
    "consumer_defensive": "XLP",
    "financials": "XLF",
    "healthcare": "XLV",
    "industrials": "XLI",
    "energy": "XLE",
    "materials": "XLB",
    "utilities": "XLU",
    "real_estate": "XLRE",
}

# 官方產業別代碼 → (名稱, 產業鍵, TWSE 類股指數)
TW_INDUSTRY: dict[str, tuple[str, str, str | None]] = {
    "01": (tk("水泥工業"), "materials", tk("水泥類指數")),
    "02": (tk("食品工業"), "consumer_defensive", tk("食品類指數")),
    "03": (tk("塑膠工業"), "materials", tk("塑膠類指數")),
    "04": (tk("紡織纖維"), "consumer_cyclical", tk("紡織纖維類指數")),
    "05": (tk("電機機械"), "industrials", tk("電機機械類指數")),
    "06": (tk("電器電纜"), "industrials", tk("電器電纜類指數")),
    "08": (tk("玻璃陶瓷"), "materials", tk("玻璃陶瓷類指數")),
    "09": (tk("造紙工業"), "materials", tk("造紙類指數")),
    "10": (tk("鋼鐵工業"), "materials", tk("鋼鐵類指數")),
    "11": (tk("橡膠工業"), "materials", tk("橡膠類指數")),
    "12": (tk("汽車工業"), "consumer_cyclical", tk("汽車類指數")),
    "14": (tk("建材營造"), "real_estate", tk("建材營造類指數")),
    "15": (tk("航運業"), "industrials", tk("航運類指數")),
    "16": (tk("觀光餐旅"), "consumer_cyclical", tk("觀光餐旅類指數")),
    "17": (tk("金融保險"), "financials", tk("金融保險類指數")),
    "18": (tk("貿易百貨"), "consumer_defensive", tk("貿易百貨類指數")),
    "19": (tk("綜合"), "default", None),
    "20": (tk("其他"), "default", tk("其他類指數")),
    "21": (tk("化學工業"), "materials", tk("化學類指數")),
    "22": (tk("生技醫療"), "healthcare", tk("生技醫療類指數")),
    "23": (tk("油電燃氣"), "utilities", tk("油電燃氣類指數")),
    "24": (tk("半導體業"), "technology", tk("半導體類指數")),
    "25": (tk("電腦及週邊設備業"), "technology", tk("電腦及週邊設備類指數")),
    "26": (tk("光電業"), "technology", tk("光電類指數")),
    "27": (tk("通信網路業"), "technology", tk("通信網路類指數")),
    "28": (tk("電子零組件業"), "technology", tk("電子零組件類指數")),
    "29": (tk("電子通路業"), "technology", tk("電子通路類指數")),
    "30": (tk("資訊服務業"), "technology", tk("資訊服務類指數")),
    "31": (tk("其他電子業"), "technology", tk("其他電子類指數")),
    "32": (tk("文化創意業"), "communication", None),
    "33": (tk("農業科技業"), "consumer_defensive", None),
    "35": (tk("綠能環保"), "industrials", tk("綠能環保類指數")),
    "36": (tk("數位雲端"), "technology", tk("數位雲端類指數")),
    "37": (tk("運動休閒"), "consumer_cyclical", tk("運動休閒類指數")),
    "38": (tk("居家生活"), "consumer_defensive", tk("居家生活類指數")),
    "91": (tk("存託憑證"), "default", None),
}
# 電信業者在官方分類屬於「通信網路業」，財務特性接近公用事業，改用通訊服務門檻
TELECOM = {"2412", "3045", "4904"}


@dataclass(frozen=True)
class SectorProfile:
    """各指標的 (0 分, 100 分) 端點；None 代表此產業不採用該指標"""

    roe: tuple[float, float] | None = (0, 0.25)
    margin: tuple[float, float] | None = (0, 0.25)
    revenue_growth: tuple[float, float] | None = (-0.05, 0.25)
    earnings_growth: tuple[float, float] | None = (-0.1, 0.3)
    debt_to_equity: tuple[float, float] | None = (200, 30)  # 越低越好
    current_ratio: tuple[float, float] | None = (0.8, 2.0)
    pe_expensive: float = 40  # 預估本益比高於此值視為偏貴
    cyclical: bool = False  # 景氣循環產業：低本益比可能是獲利高峰
    notes: list[str] = field(default_factory=list)


SECTOR_PROFILES: dict[str, SectorProfile] = {
    "default": SectorProfile(),
    "financials": SectorProfile(
        roe=(0, 0.15),
        margin=None,
        revenue_growth=(-0.05, 0.15),
        earnings_growth=(-0.1, 0.25),
        debt_to_equity=None,
        current_ratio=None,
        pe_expensive=20,
        notes=[tk("金融業的負債是營業資產，不採用負債權益比與流動比率")],
    ),
    "utilities": SectorProfile(
        roe=(0, 0.12),
        margin=(0, 0.20),
        revenue_growth=(-0.05, 0.10),
        earnings_growth=(-0.1, 0.15),
        debt_to_equity=(400, 100),
        current_ratio=(0.5, 1.5),
        pe_expensive=25,
        notes=[tk("公用事業高槓桿屬常態，負債門檻較寬")],
    ),
    "real_estate": SectorProfile(
        roe=(0, 0.12),
        margin=(0, 0.30),
        revenue_growth=(-0.1, 0.20),
        earnings_growth=(-0.2, 0.30),
        debt_to_equity=(400, 100),
        current_ratio=(0.8, 2.5),
        pe_expensive=25,
        notes=[tk("不動產業高槓桿屬常態，負債門檻較寬")],
    ),
    "technology": SectorProfile(
        roe=(0, 0.30),
        margin=(0, 0.35),
        revenue_growth=(0, 0.35),
        earnings_growth=(-0.1, 0.40),
        debt_to_equity=(150, 20),
        current_ratio=(1.0, 3.0),
        pe_expensive=50,
    ),
    "communication": SectorProfile(
        roe=(0, 0.20),
        margin=(0, 0.25),
        revenue_growth=(-0.05, 0.20),
        debt_to_equity=(250, 50),
        current_ratio=(0.6, 1.5),
        pe_expensive=35,
    ),
    "consumer_defensive": SectorProfile(
        margin=(0, 0.10),
        revenue_growth=(-0.05, 0.12),
        earnings_growth=(-0.1, 0.20),
        debt_to_equity=(250, 50),
        current_ratio=(0.6, 1.5),
        pe_expensive=35,
        notes=[tk("必需消費／零售業毛利薄，淨利率門檻較低")],
    ),
    "consumer_cyclical": SectorProfile(
        roe=(0, 0.20),
        margin=(0, 0.12),
        revenue_growth=(-0.1, 0.25),
        earnings_growth=(-0.2, 0.35),
        pe_expensive=35,
    ),
    "industrials": SectorProfile(
        roe=(0, 0.20),
        margin=(0, 0.15),
        revenue_growth=(-0.05, 0.20),
        pe_expensive=30,
    ),
    "materials": SectorProfile(
        roe=(0, 0.15),
        margin=(0, 0.15),
        revenue_growth=(-0.15, 0.25),
        earnings_growth=(-0.3, 0.40),
        debt_to_equity=(150, 30),
        pe_expensive=25,
        cyclical=True,
    ),
    "energy": SectorProfile(
        roe=(0, 0.15),
        margin=(0, 0.15),
        revenue_growth=(-0.2, 0.25),
        earnings_growth=(-0.3, 0.40),
        debt_to_equity=(150, 30),
        pe_expensive=20,
        cyclical=True,
    ),
    "healthcare": SectorProfile(
        roe=(0, 0.20),
        revenue_growth=(0, 0.25),
        debt_to_equity=(150, 30),
        current_ratio=(1.0, 3.0),
        pe_expensive=45,
    ),
}


def profile(key: str) -> SectorProfile:
    return SECTOR_PROFILES.get(key) or SECTOR_PROFILES["default"]


@dataclass
class SectorInfo:
    key: str  # 產業鍵（SECTOR_PROFILES）
    label: str  # 顯示名稱，例如「半導體業」或「Technology / Semiconductors」
    source: str  # twse / yfinance / holdings / none


def tw_code(symbol: str) -> str | None:
    head, _, suffix = symbol.upper().partition(".")
    return head if suffix in ("TW", "TWO") else None


def classify(db: Session, asset: Asset, exp: dict | None) -> SectorInfo:
    """判斷商品的產業，並寫回 asset.sector / asset.industry（呼叫端負責 commit）"""
    code = tw_code(asset.symbol)
    info = SectorInfo("", "", "none")
    if code:
        sec = db.get(TwSecurity, code)
        if sec and sec.industry_code in TW_INDUSTRY:
            label, key, _ = TW_INDUSTRY[sec.industry_code]
            info = SectorInfo("communication" if code in TELECOM else key, label, "twse")
    if not info.key and exp and exp.get("sector") in YF_SECTOR:
        industry = exp.get("industry") or ""
        label = f"{exp['sector']} / {industry}" if industry else exp["sector"]
        info = SectorInfo(YF_SECTOR[exp["sector"]], label, "yfinance")
    if info.key:
        asset.sector, asset.industry = info.key, info.label[:100]
    elif asset.sector:  # 這次沒有資料來源：沿用上次的判斷
        info = SectorInfo(
            asset.sector, asset.industry or SECTOR_LABEL.get(asset.sector, ""), "cache"
        )
    return info


# ---------------------------------------------------------------- 產業趨勢


@dataclass
class Trend:
    name: str  # 指數或 ETF，例如「半導體類指數」「XLK」
    label: str  # 產業名稱
    ret_1m: float | None
    ret_3m: float | None
    market_1m: float | None
    market_3m: float | None
    benchmark: str


def _ret(series: list[tuple], days: int) -> float | None:
    if len(series) <= days:
        return None
    return series[-1][1] / series[-1 - days][1] - 1


def tw_trend(db: Session, index_name: str, label: str) -> Trend | None:
    from app.crawler import tw_market

    ind = tw_market.index_series(db, index_name, 70)
    mkt = tw_market.index_series(db, tw_market.MARKET_INDEX, 70)
    if len(ind) < 22 or len(mkt) < 22:
        return None
    return Trend(
        index_name,
        label,
        _ret(ind, 21),
        _ret(ind, 63),
        _ret(mkt, 21),
        _ret(mkt, 63),
        tk("加權指數"),
    )


def us_trend(db: Session, etf: str, label: str) -> Trend | None:
    rows = {
        r.symbol: r
        for r in db.scalars(
            select(MarketIndicator).where(MarketIndicator.symbol.in_([etf, "^GSPC"]))
        )
    }
    s, m = rows.get(etf), rows.get("^GSPC")
    if s is None or m is None or s.change_1m is None or m.change_1m is None:
        return None
    return Trend(etf, label, s.change_1m, s.change_3m, m.change_1m, m.change_3m, "S&P 500")


def trends_for(db: Session, asset: Asset, info: SectorInfo) -> list[tuple[float, Trend]]:
    """回傳 [(權重, 產業趨勢)]：個股只有一個產業；ETF 依產業曝險加權"""
    from app.services import holdings

    code = tw_code(asset.symbol)
    if asset.asset_type in ("etf", "fund"):
        out: list[tuple[float, Trend]] = []
        if code:
            for row in holdings.industry_exposure(db, code):
                if row["index"] and (t := tw_trend(db, row["index"], row["label"])):
                    out.append((row["weight"], t))
            return out
        p = db.get(EtfProfile, asset.symbol)
        for k, w in ((p.sector_weights or {}) if p else {}).items():
            key = YAHOO_ETF_SECTOR.get(k)
            if key and w and (t := us_trend(db, US_SECTOR_ETF[key], SECTOR_LABEL[key])):
                out.append((float(w), t))
        return out
    if not info.key:
        return []
    if code:
        sec = db.get(TwSecurity, code)
        entry = TW_INDUSTRY.get(sec.industry_code) if sec else None
        if entry and entry[2] and (t := tw_trend(db, entry[2], entry[0])):
            return [(1.0, t)]
        return []
    etf = US_SECTOR_ETF.get(info.key)
    if info.key == "technology" and "semiconductor" in info.label.lower():
        etf = "SMH"
    t = us_trend(db, etf, info.label) if etf else None
    return [(1.0, t)] if t else []
