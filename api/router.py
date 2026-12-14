"""API 路由聚合：所有 v1 子路由挂到一个干净的父路由上。"""
from __future__ import annotations

from fastapi import APIRouter

from api.v1 import (auth, conversations, courses, memory, models, plans,
                    requirements, students, tasks, uploads)

api_router = APIRouter()  # 子路由各自携带 /api/v1/<name> 完整前缀
for r in (auth.router, requirements.router, plans.router, tasks.router,
          conversations.router, memory.router, courses.router,
          students.router, models.router, uploads.router):
    api_router.include_router(r)

__all__ = ["api_router"]
