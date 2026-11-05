"""任务状态更新工具（EDU-FR-016 / FR-017 / BR-004）。"""
from __future__ import annotations

from core.logging import get_logger
from db.orm import SessionLocal
from db.repositories import AuditRepo, TaskRepo
from models.tool_result import ToolResult
from services.progress_service import compute_completion_rate

logger = get_logger(__name__)


def update_task_status_impl(student_id: str, task_id: str, status: str) -> ToolResult[dict]:
    """更新任务状态并返回最新完成率（由程序计算，BR-004）。"""
    try:
        with SessionLocal() as db:
            t = TaskRepo.update_status(db, task_id, student_id, status)
            if t is None:
                return ToolResult.failure(
                    "NOT_FOUND",
                    f"未找到任务 {task_id}，或该任务不属于学生 {student_id}")
            AuditRepo.log(db, action="update_task_status", student_id=student_id,
                          actor="llm", target=task_id, detail=f"-> {status}")
            counts = {
                "done": 0, "not_started": 0, "in_progress": 0, "deferred": 0,
            }
            for row in TaskRepo.query(db, student_id, plan_id=t.plan_id):
                counts[row.status] = counts.get(row.status, 0) + 1
            data = {
                "task_id": t.task_id, "title": t.title,
                "status": t.status, "due_date": t.due_date,
                "original_status": t.original_status,
                "progress": compute_completion_rate(counts),
            }
            return ToolResult.success(data, f"任务已更新为 {t.status}")
    except Exception as exc:              # noqa: BLE001
        logger.exception("update_task_status 执行失败")
        return ToolResult.failure("TOOL_ERROR", "任务状态更新失败，请稍后重试",
                                  detail=str(exc))
