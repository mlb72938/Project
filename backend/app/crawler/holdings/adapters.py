"""各投信的持股來源（2026-12 實測可用）。

| 投信 | 來源 | 內容 |
|---|---|---|
| 元大 | etfapi.yuantaetfs.com PCF/Daily（JSON） | FundWeights.StockWeights：全基金股數 |
| 統一 | ezmoney.com.tw 基金頁內嵌 JSON（DataAsset） | 全基金股數、流通單位數 |
| 群益 | capitalfund.com.tw /CFWeb/api/etf/buyback（JSON） | 全基金股數、流通單位數 |
| 富邦 | websys.fsit.com.tw Assets.aspx（HTML 表格） | 全基金股數 |
| 凱基 | kgifund.com.tw 基金頁（HTML 表格） | 全基金股數、流通單位數 |
| 永豐 | sitc.sinopac.com 現金申購買回清單（HTML 表格，POST fundId） | 全基金股數、流通單位數 |

尚未支援（不以偽裝瀏覽器或繞過防護的方式抓取）：
- 國泰：官方 API 對自動化存取回應 403。
- 中信：網站有 Imperva（Incapsula）機器人防護。
- 證交所「ETF 申贖資訊及即時淨值揭露專區」只有單位數與淨值，沒有持股；ETF e添富也沒有持股。
這些 ETF 仍使用 Yahoo 的前十大持股比例。
"""

import html
import json
import re
from datetime import date

from app.crawler import http
from app.crawler.holdings.base import (
    Adapter,
    Line,
    Snapshot,
    all_tables,
    next_weekday,
    table_after_heading,
    to_int,
    weekdays_back,
    ymd,
)
from app.i18n import tk


class Yuanta(Adapter):
    """公告日 = 持股日的下一個交易日：查「下一個平日」通常就能拿到今天收盤後的持股。"""

    key, issuer = "yuanta", "元大"
    URL = "https://etfapi.yuantaetfs.com/ectranslation/api/bridge"

    def _query(self, c, code: str, d: date) -> dict:
        params = {
            "APIType": "ETFAPI",
            "CompanyName": "YUANTAFUNDS",
            "FuncId": "PCF/Daily",
            "AppName": "ETF",
            "Platform": "ETF",
            "ticker": code,
            "date": d.strftime("%Y%m%d"),
        }
        payload = http.request(c, "GET", self.URL, params=params).json()
        return payload if isinstance(payload, dict) else {}

    def fetch(self, code: str, today: date) -> Snapshot | None:
        with http.client() as c:
            for d in [next_weekday(today), *weekdays_back(today, 3)]:
                payload = self._query(c, code, d)
                if (payload.get("PCF") or {}).get("trandate"):
                    return self.parse(code, payload)
        return None

    def parse(self, code: str, payload: dict) -> Snapshot | None:
        pcf = payload.get("PCF") or {}
        as_of = ymd(pcf.get("trandate"))
        if as_of is None:
            return None
        fw = payload.get("FundWeights") or {}
        lines: list[Line] = []
        basis = "fund"
        for r in (fw.get("StockWeights") or []) + (fw.get("ETFWeights") or []):
            if (n := to_int(r.get("qty"))) is not None:
                lines.append(Line(str(r["code"]).strip(), r.get("name") or "", n))
        if not lines:  # 沒有全基金持股時，以申購基數 × (流通單位數 ÷ 基數單位數) 推算
            comp = (payload.get("InKind") or {}).get("FundComposition") or []
            base, units = pcf.get("baseunit"), pcf.get("osunit")
            if comp and base and units:
                basis = "pcf"
                for r in comp:
                    if (n := to_int(r.get("qty"))) is not None:
                        lines.append(
                            Line(str(r["stkcd"]).strip(), r.get("name") or "", n * units // base)
                        )
        for r in fw.get("FutureWeights") or []:
            if (n := to_int(r.get("qty"))) is not None:
                lines.append(
                    Line(
                        f"{r['code']} {r.get('ym') or ''}".strip(), r.get("name") or "", n, "future"
                    )
                )
        for r in fw.get("BondWeights") or []:
            if (n := to_int(r.get("FACE_AMT"))) is not None:
                lines.append(
                    Line(str(r["code"]).strip(), r.get("name") or "", n, "bond", r.get("qty"))
                )
        return Snapshot(code, as_of, lines, basis, pcf.get("osunit"), self.key)


class UniPresident(Adapter):
    key, issuer = "uni", "統一"
    HOME = "https://www.ezmoney.com.tw/"
    LIST = "https://www.ezmoney.com.tw/ETF/Fund/Index"
    INFO = "https://www.ezmoney.com.tw/ETF/Fund/Info"
    KINDS = {"ST": "stock", "GD": "future"}
    _fund_codes: dict[str, str] = {}

    def _fund_code(self, c, code: str) -> str | None:
        if code not in self._fund_codes:
            page = http.request(c, "GET", self.LIST).text
            for fund, text in re.findall(
                r'<a[^>]*href="[^"]*fundCode=([A-Za-z0-9]+)[^"]*"[^>]*>(.*?)</a>', page, re.S | re.I
            ):
                label = re.sub(r"<[^>]+>", "", html.unescape(text)).strip()
                if label:
                    self._fund_codes.setdefault(label.split()[0], fund)
        return self._fund_codes.get(code)

    def fetch(self, code: str, today: date) -> Snapshot | None:
        with http.client() as c:
            http.request(c, "GET", self.HOME)  # 首頁會先轉址設定 cookie
            fund = self._fund_code(c, code)
            if fund is None:
                return None
            page = http.request(c, "GET", self.INFO, params={"fundCode": fund}).text
        return self.parse(code, page)

    def parse(self, code: str, page: str) -> Snapshot | None:
        tag = re.search(r'<div[^>]*id="DataAsset"[^>]*>', page)
        content = re.search(r'data-content="([^"]*)"', tag.group(0)) if tag else None
        if content is None:
            raise RuntimeError("統一投信基金頁找不到持股資料（DataAsset），網站可能已改版")
        groups = json.loads(html.unescape(content.group(1)))
        lines, as_of, units = [], None, None
        for g in groups:
            if g.get("AssetCode") == "OUT_UNIT":
                units = g.get("Value")
            kind = self.KINDS.get(g.get("AssetCode"))
            details = (g.get("Details") or []) if kind else []
            for d in details:
                as_of = as_of or ymd(d.get("TranDate"))
                n = to_int(d.get("Share"))
                if n is None:
                    continue
                c = str(d.get("DetailCode", "")).strip()
                if kind == "future" and d.get("MTH"):
                    c = f"{c} {str(d['MTH']).replace('/', '')}"
                lines.append(Line(c, d.get("DetailName") or "", n, kind, d.get("Amount")))
        if as_of is None:
            return None
        return Snapshot(code, as_of, lines, "fund", units, self.key)


class Capital(Adapter):
    key, issuer = "capital", "群益"
    LIST = "https://www.capitalfund.com.tw/CFWeb/api/etf/list"
    DETAIL = "https://www.capitalfund.com.tw/CFWeb/api/etf/buyback"
    _fund_ids: dict[str, str] = {}

    def _fund_id(self, c, code: str) -> str | None:
        if code not in self._fund_ids:
            payload = http.request(c, "POST", self.LIST, json={}).json()
            for f in (payload.get("data") or {}).get("funds") or []:
                if f.get("stockNo"):
                    self._fund_ids[str(f["stockNo"])] = str(f["fundNo"])
        return self._fund_ids.get(code)

    def fetch(self, code: str, today: date) -> Snapshot | None:
        with http.client() as c:
            fund = self._fund_id(c, code)
            if fund is None:
                return None
            for d in weekdays_back(today, 4):
                payload = http.request(
                    c, "POST", self.DETAIL, json={"fundId": fund, "date": d.isoformat()}
                ).json()
                data = payload.get("data") if payload.get("code") == 200 else None
                if data and data.get("stocks"):
                    return self.parse(code, data)
        return None

    def parse(self, code: str, data: dict) -> Snapshot | None:
        pcf = data.get("pcf") or {}
        as_of = ymd(pcf.get("date1"))
        if as_of is None:
            return None
        lines = [
            Line(str(r["stocNo"]).strip(), r.get("stocName") or "", n)
            for r in data.get("stocks") or []
            if (n := to_int(r.get("share"))) is not None
        ]
        return Snapshot(code, as_of, lines, "fund", pcf.get("totUnit"), self.key)


class Fubon(Adapter):
    """查詢日期不是交易日時，網站會自動回到最近有資料的交易日，以頁面上的「資料日期」為準。"""

    key, issuer = "fubon", "富邦"
    URL = "https://websys.fsit.com.tw/FubonETF/Trade/Assets.aspx"

    def fetch(self, code: str, today: date) -> Snapshot | None:
        with http.client() as c:
            page = http.request(
                c,
                "GET",
                self.URL,
                params={"stkId": code, "ddate": today.strftime("%Y%m%d"), "lan": "TW"},
            ).text
        return self.parse(code, page)

    def parse(self, code: str, page: str) -> Snapshot | None:
        m = re.search(r"資料日期[：:]\s*(\d{4}/\d{1,2}/\d{1,2})", page)
        as_of = ymd(m.group(1)) if m else None
        table = table_after_heading(page, "股票")
        if as_of is None or table is None:
            return None
        lines = []
        for row in table:
            if len(row) < 3 or not row[0] or row[0] in ("股票代碼", "股票合計"):
                continue
            n = to_int(row[2])
            if n is not None:
                lines.append(
                    Line(row[0], row[1], n, "stock", to_int(row[3]) if len(row) > 3 else None)
                )
        return Snapshot(code, as_of, lines, "fund", None, self.key)


class Kgi(Adapter):
    """基金頁網址使用投信內部代碼，目前沒有可查詢的對照清單，先以固定表維護。"""

    key, issuer = "kgi", "凱基"
    URL = "https://www.kgifund.com.tw/Fund/Detail"
    FUND_IDS = {"009816": "J023", "00407A": "J024"}

    def supports(self, code: str) -> bool:
        return code in self.FUND_IDS

    def fetch(self, code: str, today: date) -> Snapshot | None:
        with http.client() as c:
            page = http.request(c, "GET", self.URL, params={"fundID": self.FUND_IDS[code]}).text
        return self.parse(code, page)

    def parse(self, code: str, page: str) -> Snapshot | None:
        text = html.unescape(page)
        m = re.search(r'fund-asset__date">\s*\((\d{4}/\d{1,2}/\d{1,2})\)', text)
        as_of = ymd(m.group(1)) if m else None
        u = re.search(r"基金在外流通單位數(?:\s|<[^>]+>)*([\d,]+)", text)
        table = table_after_heading(page, "股票")
        if as_of is None or table is None:
            return None
        lines = []
        for row in table:
            if len(row) < 3 or not row[0] or row[0] == "股票代號":
                continue
            n = to_int(row[2])
            if n is not None:
                lines.append(Line(row[0], row[1], n))
        return Snapshot(
            code, as_of, lines, "fund", float(to_int(u.group(1))) if u else None, self.key
        )


class Sinopac(Adapter):
    """現金申購買回清單頁：POST fundId 取得前一個交易日的全基金持股（股數）與流通單位數。

    頁面同時有電腦版（一列一檔）與手機版（一檔一個表格）兩種表格，只解析電腦版。
    基金代號不存在時網站會回傳清單第一檔，因此要核對頁面上的證券代碼。
    """

    key, issuer = "sinopac", "永豐"
    URL = "https://sitc.sinopac.com/SinopacEtfs/Etfs/Pcf"
    HEADER = ["證券代碼", "證券名稱", "股數"]

    def fetch(self, code: str, today: date) -> Snapshot | None:
        with http.client() as c:
            page = http.request(
                c, "POST", self.URL, data={"fundId": code, "hDate": today.isoformat()}
            ).text
        return self.parse(code, page)

    def parse(self, code: str, page: str) -> Snapshot | None:
        text = html.unescape(page)
        shown = re.search(r"證[劵券]代碼[：:]\s*([0-9A-Z]+)", text)
        m = re.search(r"資料日期[：:]\s*(\d{4}/\d{1,2}/\d{1,2})", text)
        as_of = ymd(m.group(1)) if m else None
        if as_of is None or shown is None or shown.group(1) != code:
            return None
        units = None
        lines: list[Line] = []
        for table in all_tables(page):
            for row in table:
                if len(row) >= 2 and row[0] == "基金在外流通單位數" and units is None:
                    units = to_int(row[1])
            if table and table[0][:3] == self.HEADER and not lines:
                for row in table[1:]:
                    n = to_int(row[2]) if len(row) >= 3 else None
                    if row and row[0] and n is not None:
                        lines.append(Line(row[0], row[1], n))
        return Snapshot(code, as_of, lines, "fund", float(units) if units else None, self.key)


ADAPTERS: list[Adapter] = [Yuanta(), UniPresident(), Capital(), Fubon(), Kgi(), Sinopac()]

# 已知無法自動抓取的投信（畫面上說明原因）
UNSUPPORTED = {
    "國泰": tk("國泰投信網站拒絕自動化存取"),
    "中信": tk("中信投信網站有機器人防護，不自動抓取"),
}


def adapter_for(code: str, issuer: str, name: str) -> Adapter | None:
    """依發行投信（上櫃 ETF 沒有投信欄位時看名稱前綴，例如「元大美債20年」）找轉接器"""
    label = f"{issuer} {name}"
    for a in ADAPTERS:
        if a.issuer in label and a.supports(code):
            return a
    return None


def unsupported_reason(issuer: str, name: str) -> str:
    label = f"{issuer} {name}"
    for key, reason in UNSUPPORTED.items():
        if key in label:
            return reason
    return tk("此投信尚未支援持股張數")
