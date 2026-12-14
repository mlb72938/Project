"""美國國債殖利率：美國財政部每個交易日公布的 Daily Treasury Par Yield Curve Rates（官方 XML）。

1 個月到 30 年共 14 個天期，美東時間下午公布當天的收盤值，不是盤中報價。
整組都用同一個來源，各天期的日期與計算方式才一致。Yahoo 只有四個天期，而且 ^IRX（3 個月）是
國庫券的貼現率，比債券等值殖利率低約 0.1 個百分點，不能和其他天期直接相減。
"""

import xml.etree.ElementTree as ET
from datetime import UTC, date, datetime

import numpy as np
import pandas as pd
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import get_settings
from app.crawler import http
from app.crawler.market import save_indicator
from app.i18n import tk, tr
from app.models import MarketIndicator

URL = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
INTERVAL = 3.0  # 秒
_D = "{http://schemas.microsoft.com/ado/2007/08/dataservices}"
_M = "{http://schemas.microsoft.com/ado/2007/08/dataservices/metadata}"

# (symbol, 名稱, XML 欄位, 示範資料的水準 %)，依天期排序
MATURITIES: list[tuple[str, str, str, float]] = [
    ("UST1M", tk("美債 1 個月殖利率"), "BC_1MONTH", 4.29),
    ("UST1.5M", tk("美債 1.5 個月殖利率"), "BC_1_5MONTH", 4.32),
    ("UST2M", tk("美債 2 個月殖利率"), "BC_2MONTH", 4.36),
    ("UST3M", tk("美債 3 個月殖利率"), "BC_3MONTH", 4.37),
    ("UST4M", tk("美債 4 個月殖利率"), "BC_4MONTH", 4.47),
    ("UST6M", tk("美債 6 個月殖利率"), "BC_6MONTH", 4.54),
    ("UST1Y", tk("美債 1 年殖利率"), "BC_1YEAR", 4.69),
    ("UST2Y", tk("美債 2 年殖利率"), "BC_2YEAR", 4.74),
    ("UST3Y", tk("美債 3 年殖利率"), "BC_3YEAR", 4.75),
    ("UST5Y", tk("美債 5 年殖利率"), "BC_5YEAR", 4.78),
    ("UST7Y", tk("美債 7 年殖利率"), "BC_7YEAR", 4.84),
    ("UST10Y", tk("美債 10 年殖利率"), "BC_10YEAR", 4.93),
    ("UST20Y", tk("美債 20 年殖利率"), "BC_20YEAR", 5.35),
    ("UST30Y", tk("美債 30 年殖利率"), "BC_30YEAR", 5.30),
]


def parse(content: bytes) -> pd.DataFrame:
    """XML → 日期 × symbol（%）。較新的天期（1.5 個月、4 個月）在開始公布之前是空值。"""
    rows: dict[date, dict[str, float]] = {}
    for p in ET.fromstring(content).iter(f"{_M}properties"):
        day = p.findtext(f"{_D}NEW_DATE")
        if not day:
            continue
        rows[date.fromisoformat(day[:10])] = {
            symbol: float(text)
            for symbol, _, field, _ in MATURITIES
            if (text := p.findtext(f"{_D}{field}"))
        }
    frame = pd.DataFrame.from_dict(
        rows, orient="index", dtype=float, columns=[m[0] for m in MATURITIES]
    )
    return frame.sort_index()


def fetch(today: date | None = None) -> pd.DataFrame:
    """今年與去年：「今年以來」需要去年最後一天，年初也需要去年的資料算 1 個月、3 個月變動"""
    year = (today or datetime.now(UTC).date()).year
    frames = []
    with http.client() as c:
        for y in (year - 1, year):
            params = {"data": "daily_treasury_yield_curve", "field_tdr_date_value": y}
            frames.append(parse(http.request(c, "GET", URL, INTERVAL, params=params).content))
    return pd.concat(frames).sort_index()


def _demo() -> pd.DataFrame:
    days = pd.bdate_range(end=datetime.now(UTC).date(), periods=300)
    rng = np.random.default_rng(20261214)
    shared = rng.normal(0, 0.03, len(days))  # 各天期大致一起升降
    data = {}
    for symbol, _, _, level in MATURITIES:
        walk = np.cumsum(shared + rng.normal(0, 0.01, len(days)))
        data[symbol] = np.round(level + walk - walk[-1], 2)
    return pd.DataFrame(data, index=[d.date() for d in days])


def refresh(db: Session) -> int:
    demo = get_settings().market_data_provider == "demo"
    frame = _demo() if demo else fetch()
    now = datetime.now(UTC)
    count = 0
    for symbol, name, _, _ in MATURITIES:
        series = frame[symbol].dropna().astype(float)
        if series.empty:
            continue
        save_indicator(db, symbol, name, "rate", series, "demo" if demo else "treasury", now)
        count += 1
    if not count:
        raise RuntimeError(tr("美國財政部沒有回傳殖利率資料"))
    # 以前來自 Yahoo 的四筆利率（^IRX、^FVX、^TNX、^TYX）：新資料寫入後才移除
    db.execute(
        delete(MarketIndicator).where(
            MarketIndicator.category == "rate",
            MarketIndicator.symbol.not_in([m[0] for m in MATURITIES]),
        )
    )
    db.commit()
    return count
