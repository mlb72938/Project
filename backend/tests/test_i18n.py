"""後端多語：每個 tr()／tk() 的鍵都要有英文、日文翻譯，且依 Accept-Language 回傳。"""

import ast
import json
import re
from pathlib import Path

import pytest

from app.i18n import pick, tr_for

APP = Path(__file__).resolve().parents[1] / "app"
DICTS = {
    lang: json.loads((APP / "locales" / f"{lang}.json").read_text(encoding="utf-8"))
    for lang in ("en", "ja")
}


def _keys() -> dict[str, str]:
    """app/ 中 tr("…")、tk("…")、tr_for(lang, "…") 的字串常數 → 出現位置"""
    found: dict[str, str] = {}
    for path in APP.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                continue
            pos = {"tr": 0, "tk": 0, "tr_for": 1}.get(node.func.id)
            if pos is None or len(node.args) <= pos:
                continue
            arg = node.args[pos]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                found.setdefault(arg.value, f"{path.relative_to(APP.parent)}:{node.lineno}")
    return found


def _vars(s: str) -> set[str]:
    return set(re.findall(r"\{(\w+)\}", s))


KEYS = _keys()


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_every_key_is_translated(lang):
    missing = [f"{where} {key}" for key, where in KEYS.items() if key not in DICTS[lang]]
    assert not missing, f"{lang}.json 缺少 {len(missing)} 個翻譯：\n" + "\n".join(missing)
    wrong = [k for k in KEYS if _vars(DICTS[lang][k]) != _vars(k)]
    assert not wrong, f"{lang}.json 的變數與原文不同：{wrong}"


def test_pick_language():
    assert pick("en") == "en"
    assert pick("ja,en;q=0.8") == "ja"
    assert pick("zh-TW") == "zh-TW"
    assert pick("fr, en-US;q=0.5") == "en"
    assert pick("") == "zh-TW"
    assert tr_for("en", "找不到持倉") == DICTS["en"]["找不到持倉"]
    assert tr_for("ja", "不在字典裡的文字") == "不在字典裡的文字"


def test_errors_follow_accept_language(anon):
    body = {"username": "a b", "password": "short"}
    en = anon.post("/api/auth/register", json=body, headers={"Accept-Language": "en"})
    assert en.json()["detail"] == (
        "Username: only letters, digits, _ . - are allowed; Password: at least 8 characters"
    )
    ja = anon.get("/api/no-such-endpoint", headers={"Accept-Language": "ja"})
    assert ja.json()["detail"] == "この API パスは存在しません"
    zh = anon.get("/api/assets")
    assert zh.json()["detail"] == "請先登入"
    en = anon.get("/api/assets", headers={"Accept-Language": "en"})
    assert en.json()["detail"] == "Please log in first"


# ---------------------------------------------------------------- 第 3 批：後端產生的分析文字

CJK = re.compile(r"[぀-ヿ㐀-鿿]")
KANA = re.compile(r"[぀-ヿ]")
# 資料本身（商品、成分股名稱、新聞標題）維持原文
DATA_KEYS = {"name", "title", "summary", "symbol", "url", "source"}


def _strings(obj, path=""):
    """JSON 中所有字串值（略過資料欄位）→ [(路徑, 值)]"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k not in DATA_KEYS:
                yield from _strings(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _strings(v, f"{path}[{i}]")
    elif isinstance(obj, str):
        yield path, obj


def _leftover(obj, lang: str) -> list[str]:
    """英文不該有中日文；日文的漢字合理，只檢查仍是中文原文（且日文翻譯不同）的字串"""
    out = []
    for path, s in _strings(obj):
        if lang == "en" and CJK.search(s):
            out.append(f"{path}: {s}")
        elif lang == "ja" and not KANA.search(s) and DICTS["ja"].get(s, s) != s:
            out.append(f"{path}: {s}")
    return out


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_analysis_text_follows_accept_language(client, lang):
    client.post("/api/assets", json={"symbol": "AAPL"})
    client.post("/api/assets", json={"symbol": "MSFT"})
    h = {"Accept-Language": lang}
    for url in (
        "/api/analysis/AAPL/rating",
        "/api/analysis/AAPL/risk",
        "/api/analysis/AAPL?period=1y",
    ):
        r = client.get(url, headers=h)
        assert r.status_code == 200, r.text
        assert not _leftover(r.json(), lang), url
    for sym, q in (("AAPL", 10), ("MSFT", 5)):
        client.post("/api/portfolio/holdings", json={"symbol": sym, "quantity": q, "avg_cost": 100})
    r = client.post("/api/portfolio/optimize", json={"period": "2y"}, headers=h)
    assert r.status_code == 200, r.text
    assert not _leftover(r.json(), lang)
    rt = client.get("/api/analysis/AAPL/rating", headers=h).json()
    from app.schemas import DISCLAIMER

    assert rt["disclaimer"] == DICTS[lang][DISCLAIMER]


def test_stored_messages_are_localized():
    from app.errors import stored_message
    from app.i18n import localize, use_lang

    zh = (
        "台股：news.google.com 暫停中（先前回應 429 請求太頻繁），約 12 分鐘後恢復；"
        "美股：news.google.com 回應 503 服務暫時無法使用，暫停 30 分鐘"
    )
    with use_lang("en"):
        assert localize(zh) == (
            "Taiwan stocks: news.google.com is paused (it previously returned 429 Too many "
            "requests); resumes in about 12 minutes; US stocks: news.google.com returned 503 "
            "Service unavailable; pausing for 30 minutes"
        )
        # 舊紀錄的英文例外先改寫成中文再翻譯；重複套用（FastAPI 會再驗證一次回應）結果不變
        old = "0050: Client error '404 Not Found' for url 'https://www.yuantaetfs.com/x'"
        once = stored_message(old)
        assert once == "0050: www.yuantaetfs.com returned 404 Not found"
        assert stored_message(once) == once
        assert localize("持股家數由 50 驟減為 3，可能是網站改版造成解析錯誤").startswith(
            "The number of holdings dropped from 50 to 3"
        )
        assert localize("不在字典裡的訊息") == "不在字典裡的訊息"
    with use_lang("ja"):
        assert localize("投信回傳的持股是空的") == DICTS["ja"]["投信回傳的持股是空的"]
    assert localize(zh) == zh  # 中文介面原樣


def test_alert_texts_match_prometheus_rules():
    """deploy/prometheus/alerts.yml 的 summary / description 都要有對應的翻譯樣板"""
    import yaml

    from app.alerts import ALERT_TEXTS

    rules = APP.parents[1] / "deploy" / "prometheus" / "alerts.yml"
    if not rules.exists():
        pytest.skip("找不到 deploy/prometheus/alerts.yml")
    texts = set()
    for group in yaml.safe_load(rules.read_text(encoding="utf-8"))["groups"]:
        for rule in group["rules"]:
            for key in ("summary", "description"):
                v = rule.get("annotations", {}).get(key)
                if v:
                    v = re.sub(r"\{\{\s*\$labels\.(\w+)\s*\}\}", r"{\1}", v)
                    texts.add(re.sub(r"\{\{\s*\$value[^}]*\}\}", "{value}", v))
    assert texts == set(ALERT_TEXTS)
