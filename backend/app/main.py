import logging

from fastapi import Depends, FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.audit import AuditMiddleware
from app.config import get_settings
from app.database import get_db
from app.errors import default_detail, is_default_phrase, unexpected, validation_message
from app.i18n import LanguageMiddleware, pick
from app.metrics import MetricsMiddleware, metrics_endpoint, setup_metrics
from app.routers import analysis, assets, audit, auth, etf, market, ops, portfolio, tw

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
settings = get_settings()

# 資料表結構由 Alembic 管理：容器啟動時會先執行 `alembic upgrade head`
app = FastAPI(title=settings.app_name, version=settings.app_version)
app.add_middleware(AuditMiddleware)
app.add_middleware(MetricsMiddleware)
app.add_middleware(LanguageMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
for r in (auth, assets, analysis, portfolio, market, audit, ops, etf, tw):
    app.include_router(r.router)
app.include_router(etf.lookthrough_router)


# 錯誤回應一律是 {"detail": "<中文說明>"}，前端直接顯示，不會只看到狀態碼
@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    errors = [{"loc": e.get("loc"), "type": e.get("type")} for e in exc.errors()]
    return JSONResponse(
        status_code=422, content={"detail": validation_message(exc.errors()), "errors": errors}
    )


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    if is_default_phrase(exc.status_code, exc.detail):  # 例如路徑不存在時的 "Not Found"
        exc = StarletteHTTPException(exc.status_code, default_detail(exc.status_code), exc.headers)
    return await http_exception_handler(request, exc)


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    # 這裡在 LanguageMiddleware 之外執行，語言直接從標頭判斷；
    # 呼叫完 Starlette 仍會把例外往上拋，traceback 照常寫進 log
    lang = pick(request.headers.get("accept-language"))
    return JSONResponse(status_code=500, content={"detail": unexpected(lang)})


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
