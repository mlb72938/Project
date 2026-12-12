from sqlalchemy import select

from app.database import SessionLocal
from app.models import AuditLog
from tests.conftest import login_as


def test_register_login_me(anon):
    r = anon.post("/api/auth/register", json={"username": "bob", "password": "password123"})
    assert r.status_code == 201
    assert (
        anon.post(
            "/api/auth/register", json={"username": "bob", "password": "password123"}
        ).status_code
        == 409
    )

    assert (
        anon.post("/api/auth/login", json={"username": "bob", "password": "wrong-pass"}).status_code
        == 401
    )
    r = anon.post("/api/auth/login", json={"username": "bob", "password": "password123"})
    assert r.status_code == 200
    token = r.json()["access_token"]
    me = anon.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert me["username"] == "bob"


def test_validation(anon):
    assert (
        anon.post(
            "/api/auth/register", json={"username": "x", "password": "password123"}
        ).status_code
        == 422
    )
    assert (
        anon.post(
            "/api/auth/register", json={"username": "okname", "password": "short"}
        ).status_code
        == 422
    )


def test_protected_routes_require_token(anon):
    for path in ("/api/assets", "/api/portfolio", "/api/market/overview", "/api/audit/me"):
        assert anon.get(path).status_code == 401
    assert anon.get("/api/assets", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_users_are_isolated(anon):
    alice, bob = login_as(anon, "alice"), login_as(anon, "bob")
    anon.post("/api/assets", json={"symbol": "AAPL"}, headers=alice)
    anon.post(
        "/api/portfolio/holdings",
        json={"symbol": "AAPL", "quantity": 1, "avg_cost": 1},
        headers=alice,
    )
    assert len(anon.get("/api/assets", headers=alice).json()) == 1
    assert anon.get("/api/assets", headers=bob).json() == []
    assert anon.get("/api/portfolio", headers=bob).json()["holdings"] == []
    hid = anon.get("/api/portfolio", headers=alice).json()["holdings"][0]["id"]
    assert anon.delete(f"/api/portfolio/holdings/{hid}", headers=bob).status_code == 404
    # bob 也能加入同一檔商品（共用目錄）
    assert anon.post("/api/assets", json={"symbol": "AAPL"}, headers=bob).status_code == 201


def test_audit_log_records_inputs_and_redacts_password(anon):
    anon.post("/api/auth/register", json={"username": "carol", "password": "topsecret99"})
    anon.post("/api/auth/login", json={"username": "carol", "password": "wrong-password"})
    with SessionLocal() as db:
        logs = db.scalars(select(AuditLog).order_by(AuditLog.id)).all()
    assert [(log.path, log.status_code) for log in logs] == [
        ("/api/auth/register", 201),
        ("/api/auth/login", 401),
    ]
    assert logs[1].username == "carol"
    assert logs[1].body == {"username": "carol", "password": "***"}
    assert all("topsecret" not in str(log.body) for log in logs)


def test_my_activity(client):
    client.post("/api/assets", json={"symbol": "MSFT"})
    client.get("/api/assets?foo=bar")
    acts = client.get("/api/audit/me").json()
    assert acts[0]["path"] == "/api/assets" and acts[0]["query"] == "foo=bar"
    assert any(a["method"] == "POST" and a["body"]["symbol"] == "MSFT" for a in acts)
    assert all(a["method"] == "POST" for a in client.get("/api/audit/me?method=post").json())
    # 分頁：offset 跳過最新的幾筆。只看 POST，查詢本身（GET）也會被記錄，不會讓頁面位移
    for sym in ("AAPL", "NVDA"):
        client.post("/api/assets", json={"symbol": sym})
    posts = client.get("/api/audit/me?method=post").json()
    first = client.get("/api/audit/me?method=post&limit=2").json()
    second = client.get("/api/audit/me?method=post&limit=2&offset=2").json()
    assert [a["id"] for a in first + second] == [a["id"] for a in posts[:4]]


def _login(client, password):
    return client.post("/api/auth/login", json={"username": "carol", "password": password})


def test_login_lockout_after_repeated_failures(anon):
    """連續輸錯 5 次鎖定 15 分鐘（429 + Retry-After），鎖定中正確密碼也不能登入；成功登入會歸零"""
    from datetime import UTC, datetime, timedelta

    from app.models import User
    from app.security import MAX_FAILED_LOGINS

    login_as(anon, "carol", "right-pass-1")
    for _ in range(MAX_FAILED_LOGINS - 2):
        assert _login(anon, "wrong-pass").status_code == 401
    assert _login(anon, "right-pass-1").status_code == 200  # 成功登入，失敗次數歸零
    for _ in range(MAX_FAILED_LOGINS - 1):
        assert _login(anon, "wrong-pass").status_code == 401
    r = _login(anon, "wrong-pass")
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 800
    assert "15 分鐘" in r.json()["detail"]
    assert _login(anon, "right-pass-1").status_code == 429  # 鎖定中
    en = anon.post(
        "/api/auth/login",
        json={"username": "carol", "password": "right-pass-1"},
        headers={"Accept-Language": "en"},
    )
    assert en.json()["detail"].startswith("Too many wrong passwords")
    with SessionLocal() as db:  # 鎖定時間過了就能登入
        user = db.scalar(select(User).where(User.username == "carol"))
        user.locked_until = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert _login(anon, "right-pass-1").status_code == 200
    # 不存在的帳號回同樣的訊息
    r = anon.post("/api/auth/login", json={"username": "nobody", "password": "x"})
    assert r.status_code == 401 and r.json()["detail"] == "帳號或密碼錯誤"


def test_change_password_invalidates_old_tokens(anon):
    import time

    old = login_as(anon, "dave", "old-pass-123")
    url = "/api/auth/password"
    r = anon.post(
        url, json={"current_password": "nope", "new_password": "new-pass-456"}, headers=old
    )
    assert r.status_code == 400 and r.json()["detail"] == "目前的密碼不正確"
    r = anon.post(
        url, json={"current_password": "old-pass-123", "new_password": "old-pass-123"}, headers=old
    )
    assert r.status_code == 400 and "相同" in r.json()["detail"]
    r = anon.post(
        url, json={"current_password": "old-pass-123", "new_password": "short"}, headers=old
    )
    assert r.status_code == 422 and r.json()["detail"].startswith("新密碼：")
    time.sleep(1.1)  # 舊 token 與改密碼不在同一秒
    r = anon.post(
        url, json={"current_password": "old-pass-123", "new_password": "new-pass-456"}, headers=old
    )
    assert r.status_code == 200
    new = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert anon.get("/api/auth/me", headers=new).status_code == 200  # 目前的裝置維持登入
    stale = anon.get("/api/auth/me", headers=old)
    assert stale.status_code == 401 and stale.json()["detail"] == "密碼已變更，請重新登入"
    login = lambda p: anon.post("/api/auth/login", json={"username": "dave", "password": p})  # noqa: E731
    assert login("old-pass-123").status_code == 401
    assert login("new-pass-456").status_code == 200
    with SessionLocal() as db:  # 新舊密碼都不會出現在活動紀錄
        bodies = [a.body for a in db.scalars(select(AuditLog).where(AuditLog.path == url))]
    assert bodies and all("pass-" not in str(b) for b in bodies)
