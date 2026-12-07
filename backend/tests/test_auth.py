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
