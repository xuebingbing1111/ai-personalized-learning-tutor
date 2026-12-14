"""任务接口：查询 / 状态更新 / 延期（EDU-FR-016 / 017 + FR-004 分阶段）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from api.envelope import ok, page
from core.deps import get_current_student, get_current_student_id
from core.errors import NotFoundError
from db.orm import SessionLocal, Student, get_db
from db.repositories import AuditRepo, TaskRepo
from memory.long_term import remember_on_event
from models.api import DeferTaskIn, UpdateTaskStatusIn
from models.enums import TaskStatus
from services.progress_service import progress_of, progress_by_stage

router = APIRouter(prefix="/api/v1/tasks", tags=["tasks"])


@router.get("")
def list_tasks(day: str | None = Query(default=None, description="YYYY-MM-DD"),
               stage: str | None = None,
               status: TaskStatus | None = None,
               student: Student = Depends(get_current_student),
               db: Session = Depends(get_db)) -> dict:
    """FR-004：按天 / 阶段 / 状态过滤任务。"""
    tasks = TaskRepo.query(db, student.student_id, day=day, stage=stage,
                           status=status.value if status else None)
    return page([{
        "task_id": t.task_id, "title": t.title, "due_date": t.due_date,
        "stage": t.stage, "status": t.status,
        "planned_minutes": t.planned_minutes,
        # U15/M6：任务关联课程 ID（旧数据为 NULL，前端按需展示）
        "course_id": t.course_id,
        "completed_at": t.completed_at,
    } for t in tasks])


@router.get("/progress")
def progress(student: Student = Depends(get_current_student),
             db: Session = Depends(get_db)) -> dict:
    """FR-015：完成率（BR-004：数据库统计）。"""
    return ok({
        "overall": progress_of(db, student.student_id),
        "by_stage": progress_by_stage(db, student.student_id),
    })


@router.patch("/{task_id}/status")
def update_status(task_id: str, body: UpdateTaskStatusIn,
                  student: Student = Depends(get_current_student),
                  db: Session = Depends(get_db)) -> dict:
    t = TaskRepo.update_status(db, task_id, student.student_id,
                               body.status.value)
    if t is None:
        raise NotFoundError("任务不存在或不属于当前学生")
    AuditRepo.log(db, action="update_task_status", student_id=student.student_id,
                  actor="student", target=task_id,
                  detail=f"-> {body.status.value}")
    # 触发点 3：任务完成 -> 记忆（学生做完事情后值得记的偏好/弱点）
    memory_updates = []
    if body.status == TaskStatus.DONE:
        try:
            memory_updates = remember_on_event(
                student.student_id, f"完成了学习任务《{t.title}》", "task_done")
        except Exception:                 # noqa: BLE001
            memory_updates = []
    return ok({"task_id": t.task_id, "title": t.title, "status": t.status,
               # U14/M5：progress 统一用全部历史口径（scope="all" 默认值）
               "progress": progress_of(db, student.student_id),
               "memory_updates": memory_updates},
              message=f"任务已更新为 {body.status.value}")


@router.post("/{task_id}/defer")
def defer(task_id: str, body: DeferTaskIn,
          student: Student = Depends(get_current_student),
          db: Session = Depends(get_db)) -> dict:
    """FR-016：延期（保留原始状态 + 记录原因）。"""
    t = TaskRepo.get(db, task_id, student.student_id)
    if t is None:
        raise NotFoundError("任务不存在或不属于当前学生")
    t = TaskRepo.update_status(db, task_id, student.student_id, "deferred")
    t.due_date = body.new_due_date.isoformat()
    db.commit()
    AuditRepo.log(db, action="defer_task", student_id=student.student_id,
                  actor="student", target=task_id,
                  detail=f"{body.new_due_date} {body.reason or ''}")
    return ok({"task_id": t.task_id, "title": t.title,
               "new_due_date": t.due_date, "status": t.status,
               "original_status": t.original_status},
              message="任务已延期")
