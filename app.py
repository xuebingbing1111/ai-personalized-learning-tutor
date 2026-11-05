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
from core.config import settings
from core.exception_handlers import register_exception_handlers
from core.logging import get_logger
from db.orm import init_db
from db.seed_courses import main as seed_courses

logger = get_logger("app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """启动时建表 + 种子课程（幂等）。"""
    init_db()
    seed_courses()
    logger.info("应用启动完成 provider=%s db=%s",
                settings.llm_provider, settings.db_path)
    yield
    logger.info("应用关闭")


app = FastAPI(
    title="AI 个性化学习规划与辅导系统",
    version="1.0.0",
    description="SRS-AI-EDU-001 V1.0 教学实现：LangChain + FastAPI + SQLite",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],           # 教学版：全放行；生产应收紧
    allow_methods=["*"],
    allow_headers=["*"],
)

register_exception_handlers(app)
app.include_router(api_router)


@app.get("/healthz", tags=["ops"])
def healthz() -> dict:
    return {"status": "ok", "provider": settings.llm_provider,
            "db": settings.db_path}


# 静态前端（SPA）：挂在根路径，必须在路由之后（FastAPI 不冲突，路径已注册）
from pathlib import Path as _Path          # noqa: E402
_STATIC = _Path(__file__).parent / "static"
if _STATIC.exists():
    app.mount("/", StaticFiles(directory=str(_STATIC), html=True),
              name="static")
