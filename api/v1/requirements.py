"""学习需求接口：解析 / 保存 / 修改（EDU-FR-001~003 + BR-007 前置）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from api.envelope import ok
from chains.requirement_chain import parse_requirement
from core.deps import get_current_student, get_current_student_id
from core.errors import NotFoundError
from core.timing import timer
from db.orm import SessionLocal, Student, get_db
from db.repositories import AuditRepo, RequirementRepo, StudentRepo
from memory.long_term import remember_on_event
from models.api import ParseRequirementIn, SaveRequirementIn
from models.requirement import RequirementPatch

router = APIRouter(prefix="/api/v1/requirements", tags=["requirements"])


@router.post("/parse")
def parse(body: ParseRequirementIn,
          student: Student = Depends(get_current_student)) -> dict:
    """FR-001/002：LLM 解析 + 缺字段生成追问话术。"""
    with timer("requirement_parse"):
        result = parse_requirement(body.text)
    with SessionLocal() as db:
        AuditRepo.log(db, action="parse_requirement",
                      student_id=student.student_id, actor="student",
                      detail=f"text={body.text[:100]}")
    return ok(result, message="解析完成" if not result.get("degraded")
              else "解析失败，已降级为追问模式")


@router.post("")
def save(body: SaveRequirementIn,
         student: Student = Depends(get_current_student),
         db: Session = Depends(get_db)) -> dict:
    """FR-003：保存需求（同一学生旧需求自动 superseded）。"""
    req = RequirementRepo.create(
        db, student_id=student.student_id,
        learning_goal=body.learning_goal, current_level=body.current_level,
        target_date=body.target_date.isoformat(),
        daily_minutes=body.daily_minutes, weak_topics=body.weak_topics,
        raw_input=body.raw_input)
    RequirementRepo.supersede(db, student.student_id, keep_id=req.requirement_id)
    StudentRepo.update(db, student.student_id, level=body.current_level)

    # 触发点 1：需求保存 -> 长期记忆（学生自述是最高质量画像来源）
    profile_text = (f"学习目标：{body.learning_goal}；当前水平：{body.current_level}；"
                    f"薄弱点：{'、'.join(body.weak_topics) or '无'}")
    try:
        memory_updates = remember_on_event(
            student.student_id, profile_text, "requirement_saved")
    except Exception:                     # noqa: BLE001 —— 记忆失败不阻塞主流程
        memory_updates = []

    return ok({"requirement_id": req.requirement_id,
               "memory_updates": memory_updates}, message="需求已保存")


@router.get("/current")
def current(student: Student = Depends(get_current_student),
            db: Session = Depends(get_db)) -> dict:
    req = RequirementRepo.current(db, student.student_id)
    if req is None:
        return ok(None, message="尚未填写学习需求")
    return ok({
        "requirement_id": req.requirement_id,
        "learning_goal": req.learning_goal, "current_level": req.current_level,
        "target_date": req.target_date, "daily_minutes": req.daily_minutes,
        "weak_topics": req.weak_topics_list, "status": req.status,
    })


@router.patch("/current")
def patch(body: RequirementPatch,
          student: Student = Depends(get_current_student),
          db: Session = Depends(get_db)) -> dict:
    """FR-003：修改目标/日期/时长（只有 active 需求可改）。"""
    req = RequirementRepo.current(db, student.student_id)
    if req is None:
        raise NotFoundError("尚未填写学习需求，无法修改")
    fields = body.model_dump(exclude_none=True)
    if not fields:
        return ok(message="没有需要修改的字段")
    if "target_date" in fields:
        fields["target_date"] = fields["target_date"].isoformat()
    req = RequirementRepo.update(db, req.requirement_id,
                                 student.student_id, **fields)
    return ok({"requirement_id": req.requirement_id,
               "updated_fields": list(fields)}, message="需求已更新")
