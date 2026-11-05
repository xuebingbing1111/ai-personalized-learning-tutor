"""完成率与进度统计（EDU-FR-015 / EDU-BR-004）—— 全项目唯一的完成率来源。

接口层、阶段总结、模型工具都调这里；它只接收"数据库统计值"，
不接收任何模型输入 —— 这就是 BR-004 的物理实现。
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from db.repositories import PlanRepo, TaskRepo
from models.enums import TaskStatus


def compute_completion_rate(counts: dict[str, int]) -> dict:
    """纯函数：counts 形如 {"done": 2, "not_started": 3}，返回完成率与明细。"""
    total = sum(counts.values())
    done = counts.get(TaskStatus.DONE.value, 0)
    rate = round(done / total, 4) if total else 0.0
    return {
        "total": total,
        "done": done,
        "in_progress": counts.get(TaskStatus.IN_PROGRESS.value, 0),
        "not_started": counts.get(TaskStatus.NOT_STARTED.value, 0),
        "deferred": counts.get(TaskStatus.DEFERRED.value, 0),
        "completion_rate": rate,
        "completion_percent": f"{rate * 100:.1f}%",
    }


def progress_of(db: Session, student_id: str, plan_id: str | None = None) -> dict:
    """从数据库统计并计算（EDU-BR-004）。"""
    pid = plan_id
    if pid is None:
        plan = PlanRepo.current(db, student_id)
        pid = plan.plan_id if plan else None
    return compute_completion_rate(TaskRepo.counts(db, student_id, plan_id=pid))


def progress_by_stage(db: Session, student_id: str) -> dict[str, dict]:
    """按阶段统计（EDU-FR-015 的分阶段视图 / 接口 F6）。"""
    buckets: dict[str, dict[str, int]] = {}
    for task in TaskRepo.query(db, student_id):
        stage = task.stage or "未分阶段"
        b = buckets.setdefault(stage, {})
        b[task.status] = b.get(task.status, 0) + 1
    return {stage: compute_completion_rate(counts) for stage, counts in buckets.items()}
