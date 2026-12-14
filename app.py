"""FastAPI 应用入口：lifespan 建库 + 路由 + 静态前端 + 健康检查。

启动：
    python -m uvicorn app:app --reload --port 8000
访问：
    http://127.0.0.1:8000/          前端页面
    http://127.0.0.1:8000/docs      OpenAPI 文档
    http://127.0.0.1:8000/healthz   健康检查
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from api.router import api_router
from core.config import settings, validate_security_config
from core.exception_handlers import register_exception_handlers
from core.logging import get_logger
from db.orm import init_db
from db.seed_courses import main as seed_courses

logger = get_logger("app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """启动时安全校验 + 建表 + 种子课程（幂等）。

    U01/C1：第一步先校验 JWT_SECRET，默认/空密钥直接抛异常拒绝启动
    （fail-fast），防止服务带着可伪造身份的密钥对外服务。
    """
    validate_security_config()
    init_db()
    seed_courses()
    logger.info("应用启动完成 provider=%s db=%s",
                settings.llm_provider, settings.db_path)
    yield
    logger.info("应用关闭")


# U21/L5：OpenAPI 文档开关——DOCS_ENABLED 默认 False（生产不暴露接口文档），
# 关闭时 docs_url/redoc_url/openapi_url 传 None（路由根本不注册，而非仅隐藏）
_DOCS = settings.docs_enabled

app = FastAPI(
    title="AI 个性化学习规划与辅导系统",
    version="1.0.0",
    description="SRS-AI-EDU-001 V1.0 教学实现：LangChain + FastAPI + SQLite",
    lifespan=lifespan,
    docs_url="/docs" if _DOCS else None,
    redoc_url="/redoc" if _DOCS else None,
    openapi_url="/openapi.json" if _DOCS else None,
)

# U21/L4：CORS 白名单（CORS_ORIGINS 配置，默认本地两个）。
# 为什么收紧：allow_origins=["*"] 允许任意第三方页面带着用户凭证跨域调用，
# 白名单只放行已知的本地前端来源
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_methods=["*"],
    allow_headers=["*"],
)

register_exception_handlers(app)
app.include_router(api_router)


@app.get("/healthz", tags=["ops"])
def healthz() -> dict:
    """健康检查（U21/L5 脱敏）：只返回存活状态。

    为什么去掉 provider/db 回显：健康检查是无需鉴权的公开端点，
    回显内部配置（LLM 厂家、数据库路径）给攻击者提供了侦察信息。
    """
    return {"status": "ok"}


# 静态前端（SPA）：挂在根路径，必须在路由之后（FastAPI 不冲突，路径已注册）
from pathlib import Path as _Path          # noqa: E402
_STATIC = _Path(__file__).parent / "static"
if _STATIC.exists():
    app.mount("/", StaticFiles(directory=str(_STATIC), html=True),
              name="static")
