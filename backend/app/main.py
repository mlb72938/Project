import logging

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.audit import AuditMiddleware
from app.config import get_settings
from app.database import get_db
from app.metrics import MetricsMiddleware, metrics_endpoint, setup_metrics
from app.routers import analysis, assets, audit, auth, etf, market, ops, portfolio, tw

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
settings = get_settings()

# 資料表結構由 Alembic 管理：容器啟動時會先執行 `alembic upgrade head`
app = FastAPI(title=settings.app_name, version=settings.app_version)
app.add_middleware(AuditMiddleware)
app.add_middleware(MetricsMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
for r in (auth, assets, analysis, portfolio, market, audit, ops, etf, tw):
    app.include_router(r.router)
app.include_router(etf.lookthrough_router)

setup_metrics()
app.add_route("/metrics", metrics_endpoint, include_in_schema=False)


@app.get("/api/health", tags=["ops"])
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "provider": settings.market_data_provider,
        "version": settings.app_version,
    }
