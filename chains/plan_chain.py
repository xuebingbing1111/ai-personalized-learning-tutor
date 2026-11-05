"""计划生成链：需求 + 课程目录 -> 计划草稿（EDU-FR-008 / 009 + BR-001/002/003）。

流程：组装提示词 -> LLM 生成 -> 结构校验 -> 业务校验
（保存草稿由 create_learning_plan 工具 / 接口层负责，链内不落库）
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from chains.common import parse_json
from core.logging import get_logger
from db.orm import SessionLocal
from db.repositories import CourseRepo, RequirementRepo
from llm.factory import get_model
from models.plan import LearningPlanDraft
from prompts.registry import render
from services.plan_rules import validate_plan

logger = get_logger(__name__)


def _today() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")


def _catalog_text() -> str:
    with SessionLocal() as db:
        courses = CourseRepo.all_active(db)
    if not courses:
        return "（课程目录为空）"
    blocks = []
    for c in courses:
        prereqs = "、".join(c.prerequisite_list) or "无"
        chapters = "；".join(
            f"{ch['title']}({ch.get('minutes', 0)}分钟)"
            for ch in c.chapter_list[:8])
        blocks.append(
            f"- {c.course_id}《{c.name}》 类别:{c.category} 总时长:{c.total_minutes}分钟\n"
            f"  先修:{prereqs}\n  章节:{chapters}")
    return "\n".join(blocks)


def _requirement_text(student_id: str) -> str:
    with SessionLocal() as db:
        req = RequirementRepo.current(db, student_id)
    if req is None:
        return "（学生尚未填写学习需求）"
    weak = "、".join(req.weak_topics_list) or "无"
    return (f"学习目标：{req.learning_goal}\n当前水平：{req.current_level}\n"
            f"期望完成日期：{req.target_date}\n每日可学：{req.daily_minutes} 分钟\n"
            f"薄弱点：{weak}")


def generate_plan_draft(student_id: str) -> dict:
    """生成计划草稿（不落库，返回结构 + 校验结果给接口层决定去向）。"""
    model = get_model("plan")
    system = render("plan_system", today=_today())
    user = render("plan_user", requirement=_requirement_text(student_id),
                  catalog=_catalog_text())

    for attempt in (1, 2):
        try:
            resp = model.invoke([("system", system), ("human", user)])
            text = resp.text if hasattr(resp, "text") else str(resp)
            obj = parse_json(text)
            draft = LearningPlanDraft.model_validate(obj)
            break
        except Exception as exc:          # noqa: BLE001
            logger.warning("计划生成第 %d 次失败：%s", attempt, exc)
            if attempt == 2:
                return {"ok": False, "error": f"计划生成失败：{exc}",
                        "errors": [str(exc)], "warnings": []}
            continue
    else:                                  # pragma: no cover
        return {"ok": False, "error": "计划生成失败", "errors": [], "warnings": []}

    # 业务校验（BR-002/003）—— 模型说过不算，规则说了算
    from db.orm import SessionLocal as SL
    with SL() as db:
        # 任务里没有独立的课程字段，教学版按计划里出现的课程名/课程号粗匹配
        courses = CourseRepo.all_active(db)
        chosen = [c for c in courses
                  if any(c.course_id in t.title or c.name in t.title
                         for s in draft.stages for t in s.tasks)]
    result = validate_plan(draft, chosen)

    return {
        "ok": result.ok,
        "plan": draft.model_dump(mode="json"),
        "errors": result.errors,
        "warnings": result.warnings,
    }
