"""投信持股轉接器的共用型別與 HTML 表格解析（只用標準函式庫）。"""

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from html.parser import HTMLParser


@dataclass
class Line:
    code: str
    name: str
    shares: int  # 股票：股數；期貨：口數；債券：面額
    kind: str = "stock"  # stock / future / bond
    amount: float | None = None  # 投信揭露的市值（若有）


@dataclass
class Snapshot:
    code: str
    as_of: date
    lines: list[Line] = field(default_factory=list)
    basis: str = "fund"  # fund = 全基金持股；pcf = 由每個申購基數推算
    total_units: float | None = None
    source: str = ""


class Adapter:
    key = ""  # 轉接器代號，存在 etf_holding_snapshots.source
    issuer = ""  # 比對投信名稱或 ETF 名稱，例如「元大」

    def supports(self, code: str) -> bool:
        return True

    def fetch(self, code: str, today: date) -> Snapshot | None:
        """抓取最新一期的持股；投信尚未公布時回傳 None。"""
        raise NotImplementedError


def to_int(text) -> int | None:
    if text is None:
        return None
    if isinstance(text, int | float):
        return int(round(text))
    s = re.sub(r"[,\s]", "", str(text))
    try:
        return int(round(float(s)))
    except ValueError:
        return None


def ymd(text) -> date | None:
    """'2026-12-04T00:00:00'、'2026/12/04'、'20261204'、'2026/12/4 上午 12:00:00' → date"""
    m = re.search(r"(\d{4})[-/]?(\d{1,2})[-/]?(\d{1,2})", str(text or ""))
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def weekdays_back(today: date, n: int) -> list[date]:
    """today（含）往前的 n 個平日"""
    out, d = [], today
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return out


def next_weekday(d: date) -> date:
    d += timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


class _Collector(HTMLParser):
    """依序收集標題（h1–h6）與表格（每列的儲存格文字）"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.events: list[tuple[str, object]] = []
        self._heading: list[str] | None = None
        self._tables: list[list[list[str]]] = []
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._heading = []
        elif tag == "table":
            self._tables.append([])
        elif tag == "tr" and self._tables:
            self._tables[-1].append([])
        elif tag in ("td", "th") and self._tables:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6") and self._heading is not None:
            self.events.append(("heading", "".join(self._heading).strip()))
            self._heading = None
        elif tag in ("td", "th") and self._cell is not None and self._tables:
            if not self._tables[-1]:
                self._tables[-1].append([])
            self._tables[-1][-1].append(re.sub(r"\s+", " ", "".join(self._cell)).strip())
            self._cell = None
        elif tag == "table" and self._tables:
            rows = [r for r in self._tables.pop() if r]
            self.events.append(("table", rows))

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)
        if self._heading is not None:
            self._heading.append(data)


def table_after_heading(html_text: str, heading: str) -> list[list[str]] | None:
    """標題文字等於 heading 之後的第一個表格"""
    p = _Collector()
    p.feed(html_text)
    found = False
    for kind, value in p.events:
        if kind == "heading":
            found = value == heading
        elif kind == "table" and found:
            return value  # type: ignore[return-value]
    return None


def all_tables(html_text: str) -> list[list[list[str]]]:
    """頁面上所有表格（依出現順序）"""
    p = _Collector()
    p.feed(html_text)
    return [v for k, v in p.events if k == "table"]  # type: ignore[misc]
