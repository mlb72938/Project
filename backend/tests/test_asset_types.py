"""觀察清單「類型」機制：自動判斷、台股代號補全、查無代號不產生假商品、更新失敗沿用快取。"""

import types

import pandas as pd
import pytest

from app.config import get_settings
from app.services import classify
from app.services import market_data as md

# ---------------------------------------------------------------- 單元：判斷規則


@pytest.mark.parametrize(
    ("symbol", "instrument", "hint", "expected"),
    [
        ("AAPL", "EQUITY", None, ("stock", "", "auto")),
        ("QQQ", "ETF", "stock", ("etf", "", "auto")),  # 使用者選錯也以資料來源為準
        ("BTC-USD", None, "stock", ("crypto", "", "auto")),
        ("^DJI", None, "stock", ("index", "", "auto")),
        ("TWD=X", None, None, ("fx", "", "auto")),
        ("GC=F", None, None, ("futures", "", "auto")),
        ("0050.TW", None, "stock", ("etf", "", "auto")),
        ("00632R.TW", None, None, ("etf", "反向", "auto")),
        ("00679B.TWO", "ETF", None, ("etf", "債券", "auto")),
        ("2330.TW", None, None, ("stock", "", "default")),
        ("VFIAX", "MUTUALFUND", None, ("fund", "", "auto")),
        ("XYZ", None, "etf", ("etf", "", "user")),  # 判斷不出來才採用提示
    ],
)
def test_classify(symbol, instrument, hint, expected):
    c = classify.classify(symbol, instrument, hint)
    assert (c.asset_type, c.subtype, c.source) == expected


def test_candidates():
    assert classify.candidates(" 2330 ") == ["2330.TW", "2330.TWO"]
    assert classify.candidates("00679b") == ["00679B.TW", "00679B.TWO"]
    assert classify.candidates("aapl") == ["AAPL"]
    assert classify.candidates("2330.TW") == ["2330.TW"]


# ---------------------------------------------------------------- API（demo 模式）


def test_add_infers_type_and_ignores_wrong_hint(client):
    for symbol, hint, expected in [
        ("BTC-USD", "stock", "crypto"),
        ("^NDX", "stock", "index"),
        ("0050.TW", "stock", "etf"),
        ("00631L.TW", None, "etf"),
    ]:
        r = client.post("/api/assets", json={"symbol": symbol, "asset_type": hint})
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["asset_type"] == expected, symbol
        assert body["type_source"] == "auto"
    assert client.get("/api/assets/00631L.TW").json()["asset_subtype"] == "槓桿"


def test_bare_tw_code_resolves_and_is_found_again(client):
    r = client.post("/api/assets", json={"symbol": "0056"})
    assert r.status_code == 201
    assert r.json()["symbol"] == "0056.TW"
    assert r.json()["currency"] == "TWD"
    # 之後用「0056」或「0056.TW」都找得到同一檔，也不會重複加入
    assert client.get("/api/assets/0056").json()["symbol"] == "0056.TW"
    assert client.post("/api/assets", json={"symbol": "0056"}).status_code == 409


def test_benchmark_and_portfolio_no_longer_force_type(client):
    """舊版：基準一律記成 index、持倉一律記成 stock"""
    client.post("/api/portfolio/holdings", json={"symbol": "0050", "quantity": 1, "avg_cost": 100})
    assert client.get("/api/assets/0050.TW").json()["asset_type"] == "etf"
    client.post("/api/assets", json={"symbol": "2330.TW"})
    client.get("/api/analysis/2330.TW/risk")  # 建立基準 ^TWII
    assert client.get("/api/assets/^TWII").json()["asset_type"] == "index"


def test_refresh_keeps_user_type_when_source_cannot_tell(client):
    """demo 模式判斷不出 QQQ 的類型：更新行情後仍維持使用者指定的 ETF，不會被改回股票"""
    r = client.post("/api/assets", json={"symbol": "QQQ", "asset_type": "etf"})
    assert r.status_code == 201
    assert client.post("/api/assets/QQQ/refresh").status_code == 200
    body = client.get("/api/assets/QQQ").json()
    assert (body["asset_type"], body["type_source"]) == ("etf", "user")


def test_etf_page_rejects_known_non_etf(client):
    client.post("/api/assets", json={"symbol": "BTC-USD"})
    r = client.get("/api/etf/BTC-USD")
    assert r.status_code == 404
    assert "加密貨幣" in r.json()["detail"]


# ---------------------------------------------------------------- 真實模式（以假的 yfinance 模擬）


def _frame(n=30, start=100.0):
    idx = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=n)
    close = [start + i for i in range(n)]
    return pd.DataFrame(
        {"Open": close, "High": close, "Low": close, "Close": close, "Volume": [1000] * n},
        index=idx,
    )


@pytest.fixture()
def fake_yf(monkeypatch):
    """可控制的 yfinance：known 中的代號有資料，其餘查無資料。"""
    import yfinance as yf

    state = {"known": {}, "down": False, "searches": []}

    def ticker(symbol):
        if state["down"]:
            raise ConnectionError("network down")
        meta = state["known"].get(symbol)

        def history(**_):
            return _frame() if meta else pd.DataFrame()

        return types.SimpleNamespace(history=history, history_metadata=meta or {})

    def search(query, **_):
        state["searches"].append(query)
        return types.SimpleNamespace(quotes=[{"symbol": "AAPL"}])

    monkeypatch.setattr(yf, "Ticker", ticker)
    monkeypatch.setattr(yf, "Search", search)
    monkeypatch.setattr(get_settings(), "market_data_provider", "yfinance")
    monkeypatch.setattr(get_settings(), "fallback_to_demo", True)  # 舊版這會產生假商品
    return state


def test_unknown_symbol_is_rejected_with_suggestion(client, fake_yf):
    r = client.post("/api/assets", json={"symbol": "APPL"})
    assert r.status_code == 404
    assert "AAPL" in r.json()["detail"]
    assert client.get("/api/assets/APPL").status_code == 404  # 沒有建立假商品


def test_tw_code_suggestions_are_tw_only(client, fake_yf):
    # 假的 Search 只回傳 AAPL：輸入台股代號時不應該被拿來建議
    r = client.post("/api/assets", json={"symbol": "4607"})
    assert r.status_code == 404
    assert "AAPL" not in r.json()["detail"]
    assert "4607.TW / 4607.TWO" in r.json()["detail"]


def test_otc_code_falls_back_to_two_suffix(client, fake_yf):
    fake_yf["known"]["00679B.TWO"] = {
        "instrumentType": "ETF",
        "currency": "TWD",
        "longName": "Yuanta US Treasury 20+ Year Bond ETF",
        "fullExchangeName": "Taipei Exchange",
    }
    r = client.post("/api/assets", json={"symbol": "00679B"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert (body["symbol"], body["asset_type"], body["asset_subtype"]) == (
        "00679B.TWO",
        "etf",
        "債券",
    )
    assert body["exchange"] == "Taipei Exchange"
    assert body["data_source"] == "yfinance"


def test_network_error_is_502_not_fake_data(client, fake_yf):
    fake_yf["down"] = True
    r = client.post("/api/assets", json={"symbol": "MSFT"})
    assert r.status_code == 502
    assert client.get("/api/assets/MSFT").status_code == 404


def test_refresh_corrects_type_and_failure_keeps_cache(client, fake_yf):
    from app.database import SessionLocal
    from app.models import Asset

    fake_yf["known"]["QQQ"] = {"instrumentType": "ETF", "currency": "USD"}
    # 模擬舊版留下的錯誤分類：QQQ 被記成股票
    assert client.post("/api/assets", json={"symbol": "QQQ"}).status_code == 201
    with SessionLocal() as db:
        a = db.query(Asset).filter_by(symbol="QQQ").one()
        a.asset_type, a.type_source, a.updated_at = "stock", "user", None
        db.commit()
    # 快取過期 → 重新抓取時以資料來源修正類型
    client.get("/api/assets/QQQ/prices")
    assert client.get("/api/assets/QQQ").json()["asset_type"] == "etf"

    # 資料來源斷線：沿用快取，不會被換成模擬資料
    with SessionLocal() as db:
        db.query(Asset).filter_by(symbol="QQQ").one().updated_at = None
        db.commit()
    fake_yf["down"] = True
    r = client.get("/api/assets/QQQ/prices?period=3mo")
    assert r.status_code == 200
    assert r.json()[-1]["close"] == 129.0
    assert client.get("/api/assets/QQQ").json()["data_source"] == "yfinance"


def test_md_search_is_optional(monkeypatch):
    import yfinance as yf

    monkeypatch.setattr(get_settings(), "market_data_provider", "yfinance")
    monkeypatch.setattr(yf, "Search", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    assert md.search_symbols("APPL") == []


def test_concurrent_add_of_same_symbol_reuses_existing(client, monkeypatch):
    """兩個請求同時新增同一檔商品：後寫入的那個改用已建立的資料，而不是回 500（高壓測試發現）"""
    from app.services import prices

    assert client.post("/api/assets", json={"symbol": "MSFT"}).status_code == 201
    original = prices.find_asset
    calls = {"n": 0}

    def stale_find(db, symbol):  # 模擬「查詢時還不存在，寫入時已被另一個請求建立」
        calls["n"] += 1
        return None if calls["n"] == 1 else original(db, symbol)

    monkeypatch.setattr(prices, "find_asset", stale_find)
    r = client.post(
        "/api/portfolio/holdings", json={"symbol": "MSFT", "quantity": 1, "avg_cost": 1}
    )
    assert r.status_code == 201, r.text
    assert len(client.get("/api/assets").json()) == 1


def test_unrecorded_reverse_split_is_adjusted():
    """台股單日變成 3 倍以上：資料來源沒還原的反分割（00632R 2024-12），之前的價格換算成同一基準"""
    import pandas as pd

    from app.services.prices import adjust_unrecorded_splits

    idx = pd.to_datetime(["2024-11-27", "2024-11-28", "2024-11-29", "2024-12-02", "2024-12-03"])
    frame = pd.DataFrame(
        {
            "open": [3.4, 3.4, 3.38, 23.1, 23.3],
            "high": [3.5, 3.45, 3.4, 23.3, 23.5],
            "low": [3.3, 3.35, 3.3, 22.9, 23.0],
            "close": [3.42, 3.40, 3.38, 23.17, 23.30],
            "volume": [7000, 7000, 7000, 1000, 1000],
        },
        index=idx,
    )
    out = adjust_unrecorded_splits("00632R.TW", frame)
    ratio = 23.17 / 3.38
    assert abs(out["close"].iloc[2] - 23.17) < 1e-9  # 分割前一天換算後與分割日相同
    assert abs(out["close"].iloc[0] - 3.42 * ratio) < 1e-9
    assert out["volume"].iloc[0] == round(7000 / ratio)
    assert (out.iloc[3:] == frame.iloc[3:]).all().all()  # 分割日之後不動
    assert out["close"].pct_change().abs().max() < 0.05
    # 非台股（例如加密貨幣）不套用；台股的一般漲跌不受影響
    assert adjust_unrecorded_splits("BTC-USD", frame) is frame
    normal = frame.iloc[3:]
    assert adjust_unrecorded_splits("0050.TW", normal) is normal


def test_price_refresh_keeps_official_subtype(anon):
    """代號判斷不出子類型（0050）時，保留證交所基金類型補上的子類型（以前每次更新行情都被清掉）"""
    from app.database import SessionLocal
    from app.models import Asset
    from app.services import prices

    with SessionLocal() as db:
        asset = prices.ensure_asset(db, "0050.TW")
        asset.asset_subtype = "國內"
        db.commit()
        prices.refresh_prices(db, asset)
        assert asset.asset_type == "etf" and asset.asset_subtype == "國內"
        lev = prices.ensure_asset(db, "00631L.TW")  # 代號字尾可判斷時以字尾為準
        assert lev.asset_subtype == "槓桿"
        assert db.get(Asset, asset.id).asset_subtype == "國內"
