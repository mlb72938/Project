"""以關鍵字字典估計新聞標題情緒，分數介於 -1（偏空）到 1（偏多）。

規則（比單純計數更接近人工判讀，測試集見 tests/test_sentiment.py）：
- 長詞優先、比對過的文字遮蔽：「創新高」不會再被「新高」重複計分。
- 否定只作用在緊接的詞：「不看好」偏空、「未見衰退」偏多；
  「不如預期」本身是偏空詞，不會因為含「不」而削弱整句。
- 程度副詞加權：「大幅成長」「sharply lower」權重 1.5 倍。
- 英文以字首邊界比對：gain 不會比對到 again、rise 不會比對到 enterprise。
- 詞有強弱：漲停、暴跌權重 2；「風險」「關稅」這類常出現在中性報導的詞權重 0.5。
- 日文另有字典（JA）：否定在詞後面（「回復せず」「上昇しない」）；
  與中文字典不重複，避免同一詞計分兩次。

仍是規則式方法，只適合當參考；可再替換成 FinBERT 或語言模型。
"""

import re

# (詞, 權重)；正值偏多、負值偏空
ZH: dict[str, float] = {
    # 偏多
    "漲停": 2,
    "創新高": 2,
    "大漲": 1.5,
    "飆漲": 1.5,
    "飆": 1,
    "勁揚": 1.5,
    "上漲": 1,
    "新高": 1,
    "反彈": 1,
    "回升": 1,
    "走高": 1,
    "收紅": 1,
    "看好": 1,
    "樂觀": 1,
    "成長": 1,
    "增長": 1,
    "強勁": 1,
    "優於預期": 1.5,
    "超預期": 1.5,
    "獲利": 0.5,
    "利多": 1,
    "買超": 1,
    "升評": 1.5,
    "調升": 1,
    "擴產": 1,
    "熱銷": 1,
    "復甦": 1,
    "突破": 1,
    "加碼": 1,
    "轉盈": 1.5,
    "降息": 0.5,
    # 偏空
    "跌停": -2,
    "暴跌": -2,
    "崩跌": -2,
    "崩盤": -2,
    "重挫": -1.5,
    "大跌": -1.5,
    "下跌": -1,
    "新低": -1,
    "走低": -1,
    "收黑": -1,
    "看壞": -1,
    "悲觀": -1,
    "衰退": -1,
    "疲弱": -1,
    "低於預期": -1.5,
    "不如預期": -1.5,
    "虧損": -1,
    "利空": -1,
    "賣超": -1,
    "降評": -1.5,
    "調降": -1,
    "裁員": -1,
    "危機": -1,
    "風險": -0.5,
    "減碼": -1,
    "通膨升溫": -1,
    "違約": -1.5,
    "制裁": -1,
    "關稅": -0.5,
    "轉虧": -1.5,
    "升息": -0.5,
}
EN: dict[str, float] = {
    r"surg(e|es|ed|ing)": 1.5,
    r"soar(s|ed|ing)?": 1.5,
    r"rall(y|ies|ied|ying)": 1,
    r"jump(s|ed|ing)?": 1,
    r"gain(s|ed|ing)?": 1,
    r"beat(s|ing)?": 1,
    r"record high(s)?": 2,
    r"upgrad(e|es|ed)": 1.5,
    r"bullish": 1,
    r"growth": 1,
    r"strong(er)?": 1,
    r"rebound(s|ed|ing)?": 1,
    r"outperform(s|ed|ing)?": 1,
    r"profit(s|able)?": 0.5,
    r"optimis(m|tic)": 1,
    r"rais(e|es|ed|ing)": 0.5,
    r"ris(e|es|ing)|rose": 1,
    r"plung(e|es|ed|ing)": -2,
    r"slump(s|ed|ing)?": -1.5,
    r"tumbl(e|es|ed|ing)": -1.5,
    r"drop(s|ped|ping)?": -1,
    r"fall(s|ing)?|fell": -1,
    r"miss(es|ed)?": -1,
    r"downgrad(e|es|ed)": -1.5,
    r"bearish": -1,
    r"recession": -1,
    r"weak(er|ness)?": -1,
    r"loss(es)?": -1,
    r"layoff(s)?": -1,
    r"crisis": -1,
    r"default(s|ed)?": -1.5,
    r"sell-?off(s)?": -1.5,
    r"cut(s)?": -0.5,
    r"declin(e|es|ed|ing)": -1,
    r"fear(s)?": -1,
    r"tariff(s)?": -0.5,
}
# 日文（Google News 日本版的標題）；與 ZH 不重複
JA: dict[str, float] = {
    # 偏多
    "ストップ高": 2,
    "最高値": 2,
    "上場来高値": 2,
    "年初来高値": 2,
    "最高益": 2,
    "急騰": 2,
    "高値更新": 1.5,
    "急伸": 1.5,
    "大幅高": 1.5,
    "上方修正": 1.5,
    "格上げ": 1.5,
    "黒字転換": 1.5,
    "続伸": 1,
    "反発": 1,
    "上昇": 1,
    "値上がり": 1,
    "堅調": 1,
    "好調": 1,
    "増益": 1,
    "増収": 1,
    "黒字": 0.5,
    "買い越し": 1,
    "買い優勢": 1,
    "利下げ": 1,
    "回復": 1,
    "上振れ": 1,
    "強気": 1,
    "株高": 1,
    "復調": 1,
    # 偏空
    "ストップ安": -2,
    "暴落": -2,
    "急落": -2,
    "赤字転落": -1.5,
    "年初来安値": -1.5,
    "大幅安": -1.5,
    "下方修正": -1.5,
    "格下げ": -1.5,
    "続落": -1,
    "反落": -1,
    "下落": -1,
    "値下がり": -1,
    "軟調": -1,
    "不振": -1,
    "減益": -1,
    "減収": -1,
    "赤字": -1,
    "売り越し": -1,
    "売り優勢": -1,
    "利上げ": -1,
    "懸念": -1,
    "安値": -1,
    "下振れ": -1,
    "弱気": -1,
    "株安": -1,
    "景気後退": -1,
    "伸び悩": -1,
    "リストラ": -1,
    "下げ": -0.5,
    "重石": -0.5,
    "関税": -0.5,
}
JA_NEGATION = ("せず", "しない", "しなかった", "できず", "できない", "ならず", "ない")
JA_INTENSIFIERS = ("大幅", "一段と")

ZH_NEGATORS = ("不", "未", "沒", "無", "非", "難")
# 含否定字但不是否定的用語：「不斷上漲」「不僅成長」
ZH_NOT_NEGATION = ("不斷", "不僅", "不只", "無不", "非常")
ZH_INTENSIFIERS = ("大幅", "暴", "狂", "急", "強力")
EN_NEGATION = re.compile(r"\b(not|no|never|without|n't)\b\W*(\w+\W+){0,2}$")
EN_INTENSIFIER = re.compile(r"\b(sharply|significantly|steeply|massively|strongly)\W+$")

_ZH_ORDER = sorted(ZH, key=len, reverse=True)
_JA_ORDER = sorted(JA, key=len, reverse=True)
_EN_RE = [(re.compile(rf"\b(?:{p})\b"), w) for p, w in EN.items()]


def _zh_score(text: str) -> tuple[float, int]:
    total, hits = 0.0, 0
    chars = list(text)
    s = text
    for word in _ZH_ORDER:
        start = 0
        while (i := s.find(word, start)) >= 0:
            w = ZH[word]
            before = s[max(0, i - 2) : i]
            # 否定詞緊接在前（中間最多隔一個字，例如「不太看好」）→ 方向相反、強度減半
            negated = any(n in before for n in ZH_NEGATORS) and not word.startswith(ZH_NEGATORS)
            if negated and not any(x in s[max(0, i - 3) : i] for x in ZH_NOT_NEGATION):
                w = -w * 0.5
            if any(s[max(0, i - len(k)) : i] == k for k in ZH_INTENSIFIERS):
                w *= 1.5
            total += w
            hits += 1
            for j in range(i, i + len(word)):  # 遮蔽已比對的文字，避免短詞重複計分
                chars[j] = " "
            s = "".join(chars)
            start = i + len(word)
    return total, hits


def _ja_score(text: str) -> tuple[float, int]:
    """長詞優先、比對過的文字遮蔽；否定接在詞後（「回復せず」）→ 方向相反、強度減半"""
    total, hits = 0.0, 0
    chars = list(text)
    s = text
    for word in _JA_ORDER:
        start = 0
        while (i := s.find(word, start)) >= 0:
            w = JA[word]
            after = s[i + len(word) : i + len(word) + 5]
            if after.startswith(JA_NEGATION):
                w = -w * 0.5
            if any(s[max(0, i - len(k)) : i] == k for k in JA_INTENSIFIERS):
                w *= 1.5
            total += w
            hits += 1
            for j in range(i, i + len(word)):
                chars[j] = " "
            s = "".join(chars)
            start = i + len(word)
    return total, hits


def _en_score(text: str) -> tuple[float, int]:
    total, hits = 0.0, 0
    for rx, w0 in _EN_RE:
        for m in rx.finditer(text):
            w = w0
            before = text[max(0, m.start() - 30) : m.start()]
            if EN_NEGATION.search(before):
                w = -w * 0.5
            if EN_INTENSIFIER.search(before):
                w *= 1.5
            total += w
            hits += 1
    return total, hits


def score(text: str) -> float:
    t = (text or "").lower()
    zh, n1 = _zh_score(t)
    ja, n3 = _ja_score(t)
    en, n2 = _en_score(t)
    if n1 + n2 + n3 == 0:
        return 0.0
    raw = zh + ja + en
    # 以命中強度正規化到 -1～1：一個中等強度的詞約 ±0.5，多個同方向的詞趨近 ±1
    return round(raw / (abs(raw) + 1.0), 3)
