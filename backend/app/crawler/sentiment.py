"""以關鍵字字典估計新聞標題情緒，分數介於 -1（偏空）到 1（偏多）。

這只是簡易示範：可再替換成 FinBERT 等模型。
"""

import re

POSITIVE = [
    # 中文
    "上漲",
    "大漲",
    "漲停",
    "飆",
    "創新高",
    "新高",
    "反彈",
    "回升",
    "走高",
    "看好",
    "樂觀",
    "成長",
    "增長",
    "強勁",
    "優於預期",
    "超預期",
    "獲利",
    "利多",
    "買超",
    "升評",
    "調升",
    "擴產",
    "熱銷",
    "復甦",
    "突破",
    "勁揚",
    "收紅",
    "加碼",
    # English
    "surge",
    "soar",
    "rally",
    "jump",
    "gain",
    "beat",
    "record high",
    "upgrade",
    "bullish",
    "growth",
    "strong",
    "rebound",
    "outperform",
    "profit",
    "optimis",
    "raise",
    "rise",
]
NEGATIVE = [
    "下跌",
    "大跌",
    "跌停",
    "重挫",
    "暴跌",
    "崩",
    "新低",
    "走低",
    "看壞",
    "悲觀",
    "衰退",
    "疲弱",
    "低於預期",
    "不如預期",
    "虧損",
    "利空",
    "賣超",
    "降評",
    "調降",
    "裁員",
    "危機",
    "風險",
    "收黑",
    "減碼",
    "通膨升溫",
    "違約",
    "制裁",
    "關稅",
    "plunge",
    "slump",
    "tumble",
    "drop",
    "fall",
    "miss",
    "downgrade",
    "bearish",
    "recession",
    "weak",
    "loss",
    "layoff",
    "crisis",
    "default",
    "selloff",
    "sell-off",
    "cut",
    "decline",
    "fear",
]
_NEGATORS = re.compile(r"(不|未|沒有|not |no )")


def score(text: str) -> float:
    t = text.lower()
    pos = sum(t.count(w.lower()) for w in POSITIVE)
    neg = sum(t.count(w.lower()) for w in NEGATIVE)
    if pos + neg == 0:
        return 0.0
    s = (pos - neg) / (pos + neg)
    # 句中有否定詞時削弱強度（粗略處理）
    if _NEGATORS.search(t):
        s *= 0.5
    return round(s, 3)
