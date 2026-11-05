"""学习进度工具（EDU-FR-015 / BR-004）。"""
from __future__ import annotations

from core.logging import get_logger
from db.orm import SessionLocal
from db.repositories import PlanRepo, StudentRepo, TaskRepo
from models.tool_result import ToolResult
from services.progress_service import compute_completion_rate, progress_by_stage

logger = get_logger(__name__)


def get_learning_progress_impl(student_id: str) -> ToolResult[dict]:
    """查询当前计划、任务清单与完成率。

    ★ BR-004：完成率由 progress_service 按数据库统计计算，模型只转述。
    """
    try:
        with SessionLocal() as db:
            if StudentRepo.get_by_id(db, student_id) is None:
                return ToolResult.failure("NOT_FOUND",
                                          f"学生 {student_id} 不存在，请先确认学生已注册")
            plan = PlanRepo.current(db, student_id)
            if plan is None:
                return ToolResult.failure(
                    "NO_ACTIVE_PLAN",
                    "该学生还没有正式生效的学习计划，无法查询进度",
                    detail=f"student_id={student_id} 无 formal 状态计划")
            tasks = TaskRepo.query(db, student_id, plan_id=plan.plan_id)
            by_stage = progress_by_stage(db, student_id)
            data = {
                "plan_id": plan.plan_id,
                "goal": plan.goal,
                "date_range": f"{plan.start_date} ~ {plan.end_date}",
                "overall": compute_completion_rate(TaskRepo.counts(
                    db, student_id, plan_id=plan.plan_id)),
                "by_stage": by_stage,
                "upcoming_tasks": [{
                    "task_id": t.task_id, "title": t.title,
                    "due_date": t.due_date, "status": t.status,
                    "planned_minutes": t.planned_minutes, "stage": t.stage,
                } for t in tasks if t.status in ("not_started", "in_progress")][:10],
            }
            return ToolResult.success(
                data, "已完成统计，完成率来自数据库计算，不是估算值")
    except Exception as exc:              # noqa: BLE001
        logger.exception("get_learning_progress 执行失败")
        return ToolResult.failure("TOOL_ERROR", "学习进度查询失败，请稍后重试",
                                  detail=str(exc))
