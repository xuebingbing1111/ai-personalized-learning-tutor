"""学生总览接口（教师可只读访问任意学生 —— EDU-BR-005 的"教师豁免只读"）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from api.envelope import ok
from core.deps import get_current_user
from core.errors import ForbiddenError, NotFoundError
from db.orm import Student, get_db
from db.repositories import (PlanRepo, RequirementRepo, StudentRepo,
                             TaskRepo)
from services.permission import require_self_or_teacher
from services.progress_service import progress_of

router = APIRouter(prefix="/api/v1/students", tags=["students"])


@router.get("/{student_id}/overview")
def overview(student_id: str, user: Student = Depends(get_current_user),
             db: Session = Depends(get_db)) -> dict:
    """教师查学生 / 学生查自己：资料 + 需求 + 计划 + 进度一次拿全。"""
    require_self_or_teacher(db, user.student_id, student_id)
    stu = StudentRepo.get_by_id(db, student_id)
    if stu is None:
        raise NotFoundError("学生不存在")

    req = RequirementRepo.current(db, student_id)
    plan = PlanRepo.current(db, student_id)
    return ok({
        "student": {"student_id": stu.student_id, "name": stu.name,
                    "level": stu.level, "role": stu.role},
        "requirement": None if req is None else {
            "learning_goal": req.learning_goal,
            "target_date": req.target_date,
            "daily_minutes": req.daily_minutes,
            "weak_topics": req.weak_topics_list},
        "plan": None if plan is None else {
            "plan_id": plan.plan_id, "goal": plan.goal,
            "date_range": f"{plan.start_date} ~ {plan.end_date}"},
        "progress": progress_of(db, student_id),
    })
