import os

# 測試預設使用 SQLite + demo 行情；CI 會以 DATABASE_URL 指向 PostgreSQL service
os.environ.setdefault("DATABASE_URL", "sqlite:///./test.db")
os.environ["MARKET_DATA_PROVIDER"] = "demo"
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-pytest-only-0123456789")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def _no_news_throttle(monkeypatch):
    """測試不等待新聞來源的請求間隔，也不沿用其他測試留下的 429 暫停狀態"""
    from app.crawler import feeds

    monkeypatch.setattr(feeds, "NEWS_INTERVAL", 0.0)
    feeds._cooldown.clear()
    yield
    feeds._cooldown.clear()


@pytest.fixture()
def anon():
    """未登入的 client（每個測試都重建資料表）"""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c
    Base.metadata.drop_all(bind=engine)


def login_as(client: TestClient, username: str, password: str = "s3cret-pass") -> dict:
    r = client.post("/api/auth/register", json={"username": username, "password": password})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture()
def client(anon):
    """已登入使用者 alice 的 client"""
    anon.headers.update(login_as(anon, "alice"))
    return anon
