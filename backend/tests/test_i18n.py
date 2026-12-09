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
