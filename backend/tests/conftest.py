import os

# 測試預設使用 SQLite + demo 行情；CI 會以 DATABASE_URL 指向 PostgreSQL service
os.environ.setdefault("DATABASE_URL", "sqlite:///./test.db")
os.environ["MARKET_DATA_PROVIDER"] = "demo"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    with TestClient(app) as c:
        yield c
    Base.metadata.drop_all(bind=engine)
