"""商品類型判斷：使用者只需輸入代號，類型由資料來源與代號規則決定。

判斷順序：
1. 資料來源回報的商品類型（yfinance chart metadata 的 instrumentType，
   抓行情時就會拿到，不需額外請求）
2. 代號規則（^ 指數、-USD 加密貨幣、=X 匯率、=F 期貨、台股 00 開頭為 ETF）
3. 使用者提供的類型（只在前兩者都判斷不出來時採用，例如 demo 模式）
"""

import re
from dataclasses import dataclass

# yfinance instrumentType → 本系統類型
INSTRUMENT_TYPES = {
    "EQUITY": "stock",
    "ETF": "etf",
    "INDEX": "index",
    "CRYPTOCURRENCY": "crypto",
    "MUTUALFUND": "fund",
    "CURRENCY": "fx",
    "FUTURE": "futures",
}

# 台股代號（不含 .TW / .TWO）：4–6 位數字，ETF 可能有一個英文字母結尾，例如 00679B、00981A
TW_CODE = re.compile(r"^\d{4,6}[A-Z]?$")
TW_SYMBOL = re.compile(r"^(\d{4,6}[A-Z]?)\.(TW|TWO)$")

# 與美股同時段交易的指數；其他 ^ 開頭的代號（^N225、^KS11…）是別的市場
US_INDEXES = {"^GSPC", "^DJI", "^IXIC", "^NDX", "^SOX", "^RUT", "^VIX"}
TW_INDEXES = {"^TWII", "^TWOII"}
# 美股代號沒有市場字尾，股別用一、兩個字母（BRK-B）；其他市場是 7203.T、0700.HK 這種格式
US_SYMBOL = re.compile(r"^[A-Z]+(-[A-Z]{1,2})?$")

# 台股 ETF 代號最後一個字母的慣例（第二階段會改用 TWSE 官方「基金類型」覆寫）
TW_ETF_SUFFIX = {
    "A": "主動式",
    "B": "債券",
    "L": "槓桿",
    "R": "反向",
    "U": "期貨/商品",
}


@dataclass(frozen=True)
class Classification:
    asset_type: str
    subtype: str
    source: str  # auto = 資料來源或代號規則；user = 使用者指定；default = 無從判斷


def candidates(symbol: str) -> list[str]:
    """使用者輸入的代號可能對應的實際代號。台股只輸入數字時先試上市（.TW）再試上櫃（.TWO）。"""
    s = symbol.strip().upper()
    if TW_CODE.match(s):
        return [f"{s}.TW", f"{s}.TWO"]
    return [s]


def tw_code(symbol: str) -> str | None:
    m = TW_SYMBOL.match(symbol.upper())
    return m.group(1) if m else None


def stock_market(symbol: str) -> str | None:
    """台股回傳 "TW"、美股回傳 "US"（含 ETF 與指數），其他市場與加密貨幣、匯率、期貨回傳 None。"""
    s = symbol.upper()
    if s in TW_INDEXES or TW_SYMBOL.match(s) or TW_CODE.match(s):
        return "TW"
    if s in US_INDEXES or US_SYMBOL.match(s):
        return "US"
    return None


def rule_type(symbol: str) -> str | None:
    """只看代號就能確定的類型；判斷不出來回傳 None。"""
    s = symbol.upper()
    if s.startswith("^"):
        return "index"
    if s.endswith("=X"):
        return "fx"
    if s.endswith("=F"):
        return "futures"
    if re.search(r"-(USD|USDT|USDC|EUR|TWD|BTC|ETH)$", s):
        return "crypto"
    code = tw_code(s)
    if code and code.startswith("00"):
        return "etf"
    return None


def subtype(symbol: str, asset_type: str) -> str:
    code = tw_code(symbol)
    if asset_type == "etf" and code and code[-1].isalpha():
        return TW_ETF_SUFFIX.get(code[-1], "")
    return ""


def classify(symbol: str, instrument_type: str | None, hint: str | None = None) -> Classification:
    detected = INSTRUMENT_TYPES.get((instrument_type or "").upper()) or rule_type(symbol)
    if detected:
        return Classification(detected, subtype(symbol, detected), "auto")
    if hint:
        return Classification(hint, subtype(symbol, hint), "user")
    return Classification("stock", "", "default")
