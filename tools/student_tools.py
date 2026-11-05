"""学生资料工具（EDU-FR-006）。"""
from __future__ import annotations

from core.logging import get_logger
from db.orm import SessionLocal
from db.repositories import RequirementRepo, StudentRepo
from models.tool_result import ToolResult

logger = get_logger(__name__)


def get_student_profile_impl(student_id: str) -> ToolResult[dict]:
    """查询学生基础资料 + 当前有效学习需求。"""
    try:
        with SessionLocal() as db:
            stu = StudentRepo.get_by_id(db, student_id)
            if stu is None:
                return ToolResult.failure(
                    "NOT_FOUND", f"学生 {student_id} 不存在，请先确认学生已注册")
            req = RequirementRepo.current(db, student_id)
            data = {
                "student_id": stu.student_id,
                "name": stu.name,
                "level": stu.level,
                "created_at": stu.created_at,
                "active_requirement": None if req is None else {
                    "learning_goal": req.learning_goal,
                    "current_level": req.current_level,
                    "target_date": req.target_date,
                    "daily_minutes": req.daily_minutes,
                    "weak_topics": req.weak_topics_list,
                },
            }
            return ToolResult.success(data, f"学生 {stu.name} 的资料")
    except Exception as exc:              # noqa: BLE001
        logger.exception("get_student_profile 执行失败")
        return ToolResult.failure("TOOL_ERROR", "学生资料查询失败，请稍后重试",
                                  detail=str(exc))
