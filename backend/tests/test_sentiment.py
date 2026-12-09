"""新聞情緒規則的人工標註測試集：方向（偏多 / 偏空 / 中性）要判斷正確"""

import pytest

from app.crawler import sentiment

# (標題, 期望方向 1 / -1 / 0)
LABELED = [
    ("台積電法說會優於預期 股價創新高", 1),
    ("外資連三日買超 台股收紅", 1),
    ("聯發科營收大幅成長 法人調升目標價", 1),
    ("AI 伺服器需求強勁 廣達擴產", 1),
    ("航運股反彈 長榮漲停", 1),
    ("分析師看好半導體復甦", 1),
    ("Nvidia shares surge to record high after earnings beat", 1),
    ("Stocks rally as inflation cools", 1),
    ("Apple upgraded to outperform", 1),
    ("Fed 降息預期升溫 美股走高", 1),
    ("營收不斷上漲 公司獲利創新高", 1),
    ("經濟未見衰退跡象", 1),
    ("台股重挫 外資賣超逾百億", -1),
    ("營收不如預期 股價跌停", -1),
    ("法人不看好面板景氣", -1),
    ("鴻海遭降評 股價走低", -1),
    ("美股暴跌 市場恐慌", -1),
    ("Tesla shares plunge after deliveries miss estimates", -1),
    ("Stocks tumble amid recession fears", -1),
    ("Intel announces layoffs as losses widen", -1),
    ("Market sell-off deepens", -1),
    ("Shares fell sharply after downgrade", -1),
    ("公司轉虧 下修財測", -1),
    ("Revenue did not rise as expected", -1),
    ("新產品發表會將於下週舉行", 0),
    ("央行理監事會議今日登場", 0),
    ("Company to hold annual meeting next week", 0),
    ("The enterprise announced a new CEO", 0),  # enterprise 不是 rise
    ("Shareholders gather again in Taipei", 0),  # again 不是 gain
    # 日文（Google News 日本版）
    ("日経平均は続伸、半導体株が上昇", 1),
    ("トヨタ、通期業績を上方修正 最高益更新へ", 1),
    ("ソニーG、格上げで急伸", 1),
    ("日経平均は反発、米ハイテク株高や円安が支え", 1),
    ("東証大引け 日経平均は反落 657円安、キオクシアが大幅安", -1),
    ("アドバンテスト反落、NVIDIA5日続落で売り優勢", -1),
    ("日経平均657円安で反落、AI半導体巡る中国懸念が相場の重石に", -1),
    ("景気は回復せず 個人消費が伸び悩む", -1),
    ("株主総会を来週開催", 0),
]


def test_japanese_dictionary_does_not_overlap_chinese():
    """同一個詞在兩個字典都有會被計分兩次"""
    assert not set(sentiment.JA) & set(sentiment.ZH)


def sign(x: float) -> int:
    return 0 if abs(x) < 0.05 else (1 if x > 0 else -1)


def test_labeled_headlines():
    wrong = [(t, e, sentiment.score(t)) for t, e in LABELED if sign(sentiment.score(t)) != e]
    assert not wrong, wrong


@pytest.mark.parametrize(
    ("text", "check"),
    [
        # 「新高」不再於「創新高」中重複計分：與只有「創新高」相同
        ("創新高", lambda s: s == sentiment.score("創新高 ")),
        # 「不如預期」本身偏空，不因含「不」而被削弱成接近 0
        ("不如預期", lambda s: s < -0.5),
        # 程度副詞加權
        ("營收大幅成長", lambda s: s > sentiment.score("營收成長")),
        ("", lambda s: s == 0),
    ],
)
def test_rules(text, check):
    assert check(sentiment.score(text))
