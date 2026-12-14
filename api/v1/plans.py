"""学习计划接口：生成草稿 / 确认 / 调整（EDU-FR-008~013 + BR-001/002/003/007）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from api.envelope import ok
from chains.plan_chain import generate_plan_draft, resolve_daily_minutes
from core.deps import get_current_student, get_current_student_id
from core.errors import BusinessRuleError, NotFoundError
from core.timing import timer
from db.orm import SessionLocal, Student, get_db
from db.repositories import (AuditRepo, DraftPlan, PlanRepo,
                             RequirementRepo, TaskRepo)
from memory.long_term import remember_on_event
from models.api import AdjustPlanIn, ConfirmPlanIn, GeneratePlanIn
from models.plan import LearningPlanDraft
from services.course_service import resolve_plan_courses
from services.plan_rules import validate_plan

router = APIRouter(prefix="/api/v1/plans", tags=["plans"])


@router.post("/generate")
def generate(body: GeneratePlanIn | None = None,
             student: Student = Depends(get_current_student)) -> dict:
    """FR-008/009：按当前有效需求生成计划草稿（含业务校验结果）。"""
    with SessionLocal() as db:
        if RequirementRepo.current(db, student.student_id) is None:
            raise BusinessRuleError("请先填写学习需求，再生成学习计划")
    with timer("plan_generate"):
        result = generate_plan_draft(student.student_id)
    if not result.get("ok"):
        raise BusinessRuleError(
            result.get("error", "计划生成失败"),
            detail="; ".join(result.get("errors", [])))

    draft = LearningPlanDraft.model_validate(result["plan"])
    # 落草稿库（BR-007：确认前只是草稿）
    with SessionLocal() as db:
        d = PlanRepo.save_draft(
            db, student_id=student.student_id,
            payload=draft.model_dump(mode="json"),
            warnings=result.get("warnings", []))
        AuditRepo.log(db, action="generate_plan", student_id=student.student_id,
                      target=d.draft_id, detail=f"goal={draft.goal}")
    return ok({"draft_id": d.draft_id, "plan": result["plan"],
               "warnings": result.get("warnings", [])},
              message="计划草稿已生成，请确认后生效")


@router.get("/drafts/{draft_id}")
def get_draft(draft_id: str,
              student: Student = Depends(get_current_student)) -> dict:
    with SessionLocal() as db:
        d = PlanRepo.get_draft(db, draft_id, student.student_id)
        if d is None:
            raise NotFoundError("草稿不存在或无权访问")
        import json as _json
        return ok({"draft_id": d.draft_id,
                   "plan": _json.loads(d.payload),
                   "warnings": _json.loads(d.warnings or "[]"),
                   "created_at": d.created_at})


@router.post("/drafts/{draft_id}/confirm")
def confirm(draft_id: str, body: ConfirmPlanIn | None = None,
            student: Student = Depends(get_current_student),
            db: Session = Depends(get_db)) -> dict:
    """BR-007 第二阶段：学生确认 -> 计划正式生效 + 任务落库。

    body.plan_payload 可选：前端允许学生在确认时微调（但微调后必须再过校验）。
    """
    d = PlanRepo.get_draft(db, draft_id, student.student_id)
    if d is None:
        raise NotFoundError("草稿不存在或无权访问")

    import json as _json
    payload = (body.plan_payload if body and body.plan_payload
               else _json.loads(d.payload))
    try:
        draft = LearningPlanDraft.model_validate(payload)
    except Exception as ve:               # noqa: BLE001
        raise BusinessRuleError(f"计划结构不合法：{ve}") from ve

    # 确认前再跑一次业务规则（防止前端微调绕过校验）。
    # U15：先过滤任务 course_id（存在且在目录中才采信，非法 -> None 走降级）；
    # U16/M6：课程集合解析统一走 resolve_plan_courses（ID 优先 + 标题降级）
    from chains.plan_chain import filter_trusted_course_ids
    filter_trusted_course_ids(draft)
    chosen = resolve_plan_courses(db, draft.all_tasks)
    result = validate_plan(draft, chosen)
    if not result.ok:
        raise BusinessRuleError("；".join(result.errors))

    # U13/M4：daily_minutes 初值——需求解析采集了每日时长则回填，否则取配置默认
    plan = PlanRepo.create(db, student_id=student.student_id,
                           goal=draft.goal,
                           start_date=draft.start_date.isoformat(),
                           end_date=draft.end_date.isoformat(),
                           status="formal",
                           daily_minutes=resolve_daily_minutes(student.student_id))
    tasks = TaskRepo.bulk_create(db, plan.plan_id, [
        {"title": t.title, "planned_minutes": t.planned_minutes,
         "due_date": t.due_date.isoformat(), "stage": t.stage,
         "course_id": t.course_id,          # U15：course_id 一并落库（已过滤合法）
         "status": "not_started"}
        for t in draft.all_tasks])
    AuditRepo.log(db, action="confirm_plan", student_id=student.student_id,
                  target=plan.plan_id,
                  detail=f"{len(tasks)} tasks")

    # 触发点 2：计划确认 -> 记忆
    try:
        memory_updates = remember_on_event(
            student.student_id,
            f"已确认学习计划：{draft.goal}（{draft.start_date} ~ {draft.end_date}）",
            "plan_confirmed")
    except Exception:                     # noqa: BLE001
        memory_updates = []

    return ok({"plan_id": plan.plan_id, "goal": plan.goal,
               "task_count": len(tasks),
               "memory_updates": memory_updates},
              message="计划已正式生效")


@router.get("/current")
def current_plan(student: Student = Depends(get_current_student),
                 db: Session = Depends(get_db)) -> dict:
    p = PlanRepo.current(db, student.student_id)
    if p is None:
        return ok(None, message="暂无生效中的学习计划")
    tasks = TaskRepo.query(db, student.student_id, plan_id=p.plan_id)
    from services.progress_service import progress_of
    return ok({
        "plan_id": p.plan_id, "goal": p.goal,
        "start_date": p.start_date, "end_date": p.end_date,
        "status": p.status, "progress": progress_of(
            db, student.student_id, p.plan_id, scope="current"),
        # U12/M4：回显每日时长；历史数据为 NULL（迁移前旧行）时返回 None
        "daily_minutes": p.daily_minutes,
        "tasks": [{"task_id": t.task_id, "title": t.title,
                   "due_date": t.due_date, "stage": t.stage,
                   "status": t.status,
                   "planned_minutes": t.planned_minutes,
                   "course_id": t.course_id} for t in tasks],
    })


@router.post("/current/adjust")
def adjust(body: AdjustPlanIn,
           student: Student = Depends(get_current_student),
           db: Session = Depends(get_db)) -> dict:
    """FR-013：调整计划（改截止日期/每日时长；原因必须记录）。

    U13/M4 修复：new_daily_minutes 旧实现是自赋值空操作，现真正写入
    learning_plan.daily_minutes 并随 set_status 的 commit 一起持久化。
    """
    p = PlanRepo.current(db, student.student_id)
    if p is None:
        raise NotFoundError("暂无生效中的学习计划")
    if body.new_target_date:
        p.end_date = body.new_target_date.isoformat()
    if body.new_daily_minutes:
        # ★ 真正落库（FR-013 落地）：修改每日学习时长
        p.daily_minutes = body.new_daily_minutes
    PlanRepo.set_status(db, p.plan_id, student.student_id, "formal")
    AuditRepo.log(db, action="adjust_plan", student_id=student.student_id,
                  target=p.plan_id,
                  detail=f"{body.reason}; daily_minutes={p.daily_minutes}")
    return ok({"plan_id": p.plan_id, "reason": body.reason,
               "daily_minutes": p.daily_minutes},
              message="调整已记录；如需重排任务请重新生成计划")
