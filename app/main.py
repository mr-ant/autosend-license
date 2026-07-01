"""FastAPI 应用入口。"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.api import admin, webhook
from app.config import get_settings
from app.database import engine
from app.services.keygen import KeygenClient
from app.tasks.scheduler import shutdown_scheduler, start_scheduler
from app.utils.logger import configure_logging, get_logger

configure_logging()
logger = get_logger(__name__)

_keygen_client: KeygenClient | None = None


def _get_keygen_client() -> KeygenClient:
    global _keygen_client
    if _keygen_client is None:
        _keygen_client = KeygenClient()
    return _keygen_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理。"""
    settings = get_settings()
    logger.info("app_starting", env=settings.app_env)

    start_scheduler()

    yield

    shutdown_scheduler()
    if _keygen_client:
        await _keygen_client.close()
    await engine.dispose()
    logger.info("app_shutdown")


app = FastAPI(
    title="淘宝/拼多多自动发码系统",
    description="基于 Keygen CE 的自动授权码发放服务",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(webhook.router, prefix="/webhook", tags=["Webhook"])
app.include_router(admin.router, tags=["Admin"])


@app.get("/health")
async def health():
    """服务健康检查。"""
    return {"status": "ok"}


@app.get("/health/database")
async def health_database():
    """数据库健康检查，异常时返回503。"""
    try:
        from sqlalchemy import text

        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except Exception as exc:
        return JSONResponse(
            status_code=503,
            content={"status": "error", "database": str(exc)},
        )


@app.get("/health/keygen")
async def health_keygen():
    """Keygen 连接健康检查，异常时返回503。"""
    try:
        client = _get_keygen_client()
        await client.validate_license("0000-0000-0000-0000")
        return {"status": "ok", "keygen": "reachable"}
    except Exception as exc:
        return JSONResponse(
            status_code=503,
            content={"status": "error", "keygen": str(exc)},
        )
