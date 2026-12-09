"""錯誤訊息要有中文說明，不能只有狀態碼或英文例外。"""

import httpx
from fastapi.testclient import TestClient

from app.errors import UNEXPECTED, describe, humanize, status_text
from app.main import app

REQ = httpx.Request("GET", "https://example.com/data")


def test_status_text_always_explains_the_code():
    assert status_text(429) == "429 請求太頻繁"
    assert status_text(502) == "502 上游服務回應錯誤"
    assert status_text(418) == "418 用戶端請求錯誤"
    assert status_text(599) == "599 伺服器錯誤"


def test_describe_http_errors():
    err = httpx.HTTPStatusError("x", request=REQ, response=httpx.Response(503, request=REQ))
    assert describe(err) == "example.com 回應 503 服務暫時無法使用"
    assert describe(httpx.ReadTimeout("timed out", request=REQ)) == "example.com 連線逾時"
    dns = httpx.ConnectError("[Errno -3] Temporary failure in name resolution", request=REQ)
    assert (
        describe(dns) == "無法連線到 example.com：DNS 查詢失敗（找不到主機，請確認網路或 DNS 設定）"
    )
    assert describe(httpx.ConnectError("boom")).startswith("無法連線：網路錯誤（ConnectError）")


def test_describe_other_errors():
    class YFRateLimitError(Exception):  # 與 yfinance 的例外同名
        pass

    assert describe(YFRateLimitError("Too Many Requests")) == (
        "Yahoo Finance 回應 429 請求太頻繁，請稍後再試"
    )
    curl = Exception(
        "Failed to perform, curl: (6) Could not resolve host: query2.finance.yahoo.com. "
        "See https://curl.se/libcurl/c/libcurl-errors.html first for more details."
    )
    assert (
        describe(curl) == "DNS 查詢失敗（找不到 query2.finance.yahoo.com，請確認網路或 DNS 設定）"
    )
    assert describe(KeyError("close")) == "未預期的錯誤（KeyError）：'close'"
    assert describe(ValueError()) == "未預期的錯誤（ValueError）"
    assert (
        describe(RuntimeError("共同交易日不足 60 天")) == "共同交易日不足 60 天"
    )  # 中文訊息原樣保留


def test_humanize_rewrites_stored_english_errors():
    old = (
        "台股: Client error '429 Too Many Requests' for url "
        "'https://news.google.com/rss/search?q=x&hl=zh-TW' For more information check: "
        "https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/429"
    )
    assert humanize(old) == "台股: news.google.com 回應 429 請求太頻繁"
    dns = "https://openapi.twse.com.tw/v1/x：[Errno -3] Temporary failure in name resolution"
    assert humanize(dns) == (
        "https://openapi.twse.com.tw/v1/x：DNS 查詢失敗（找不到主機，請確認網路或 DNS 設定）"
    )
    dup = '(psycopg.errors.UniqueViolation) duplicate key value violates unique constraint "x"'
    assert humanize(dup) == "資料重複，未寫入（違反唯一限制）"
    paused = "news.google.com 暫停中（先前回應 429），約 10 分鐘後恢復"
    assert humanize(paused) == "news.google.com 暫停中（先前回應 429 請求太頻繁），約 10 分鐘後恢復"
    assert humanize("已是中文的訊息") == "已是中文的訊息"


def test_validation_errors_are_chinese(anon):
    r = anon.post("/api/auth/register", json={"username": "a!", "password": "short"})
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert "帳號：至少 3 個字元" in detail
    assert "密碼：至少 8 個字元" in detail
    r = anon.post("/api/auth/register", json={"username": "bad name", "password": "long-enough"})
    assert r.json()["detail"] == "帳號：只能使用英文字母、數字與 _ . -"
    r = anon.post("/api/auth/register", json={"password": "long-enough"})
    assert r.json()["detail"] == "帳號：必填"


def test_validation_errors_for_numbers_and_choices(client):
    r = client.post(
        "/api/portfolio/holdings", json={"symbol": "AAPL", "quantity": 0, "avg_cost": "x"}
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "數量：需大於 0；平均成本：需為數字"
    r = client.patch("/api/auth/me", json={"base_currency": "GBP"})
    assert r.json()["detail"].startswith("基準幣別：只能是 ")
    r = client.get("/api/audit/me?limit=abc")
    assert r.json()["detail"] == "筆數：需為整數"


def test_framework_defaults_are_translated(anon):
    r = anon.get("/api/no-such-endpoint")
    assert r.status_code == 404 and r.json()["detail"] == "找不到這個 API 路徑"
    r = anon.delete("/api/health")
    assert r.status_code == 405 and r.json()["detail"] == "這個 API 不支援此操作方法"
    r = anon.get("/api/assets")
    assert r.status_code == 401 and r.json()["detail"] == "請先登入"


def test_unexpected_errors_return_a_message():
    def boom():
        raise RuntimeError("secret internals")

    app.add_api_route("/_test/boom", boom)
    try:
        with TestClient(app, raise_server_exceptions=False) as c:
            r = c.get("/_test/boom")
        assert r.status_code == 500
        assert r.json() == {"detail": UNEXPECTED}  # 不外洩內部例外內容
    finally:
        app.router.routes = [
            x for x in app.router.routes if getattr(x, "path", "") != "/_test/boom"
        ]
