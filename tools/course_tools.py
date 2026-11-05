"""课程相关工具（EDU-FR-005 / 006 / 007）。"""
from __future__ import annotations

from core.logging import get_logger
from db.orm import SessionLocal
from db.repositories import AuditRepo, CourseRepo
from models.tool_result import ToolResult

logger = get_logger(__name__)


def get_course_catalog_impl(keyword: str) -> ToolResult[list[dict]]:
    """按关键字查询课程列表及其先修要求（SRS 表 7-1）。"""
    try:
        with SessionLocal() as db:
            courses = CourseRepo.search(db, keyword=keyword, limit=10)
            if not courses:
                # 关键：查不到是"失败"而不是"空成功"（BR-009 的反面教材）
                return ToolResult.failure(
                    "NOT_FOUND",
                    f"没有找到与「{keyword}」相关的课程，请换一个关键字或联系老师补充课程目录")
            data = [{
                "course_id": c.course_id,
                "name": c.name,
                "category": c.category,
                "total_minutes": c.total_minutes,
                "prerequisites": c.prerequisite_list,
                "chapters": c.chapter_list,
            } for c in courses]
            AuditRepo.log(db, action="tool_call", actor="llm",
                          target="get_course_catalog", detail=f"keyword={keyword}")
            return ToolResult.success(data, f"找到 {len(data)} 门相关课程")
    except Exception as exc:              # noqa: BLE001 —— 工具层必须兜住所有异常
        logger.exception("get_course_catalog 执行失败")
        return ToolResult.failure("TOOL_ERROR", "课程目录查询失败，请稍后重试",
                                  detail=str(exc))
