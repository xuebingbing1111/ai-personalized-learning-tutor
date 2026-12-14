"""计划生成链：需求 + 课程目录 -> 计划草稿（EDU-FR-008 / 009 + BR-001/002/003）。

流程：组装提示词 -> LLM 生成 -> 结构校验 -> 业务校验
（保存草稿由 create_learning_plan 工具 / 接口层负责，链内不落库）

U13/M4：提供 resolve_daily_minutes——计划确认落库时 daily_minutes 初值来源
（需求解析采集了每日时长则回填采集值，否则取配置 DEFAULT_DAILY_MINUTES）。
U15/M6：提示词要求模型按课程目录输出任务 course_id；解析后「存在且在目录中
才采信」，非法 ID 置 None 走标题匹配降级。
"""
from __future__ import annotations

from datetime import datetime, timezone

from chains.common import parse_json
from core.config import settings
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
        # U15：目录文本显式给出 course_id 原文，供模型在任务 JSON 中按 ID 选择
        blocks.append(
            f"- 课程ID:{c.course_id}《{c.name}》 类别:{c.category} 总时长:{c.total_minutes}分钟\n"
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


def resolve_daily_minutes(student_id: str) -> int:
    """计划确认落库时 daily_minutes 的初值来源（U13/M4，用户拍板方案）。

    参数 student_id：当前学生（token 注入）。
    返回：需求解析已采集每日时长 -> 返回采集值；否则返回配置
    DEFAULT_DAILY_MINUTES（默认 60）。
    """
    with SessionLocal() as db:
        req = RequirementRepo.current(db, student_id)
        if req is not None and req.daily_minutes:
            return req.daily_minutes
    # 无有效需求（理论上 confirm 前必有需求，此处为兜底）
    return settings.default_daily_minutes


def filter_trusted_course_ids(draft: LearningPlanDraft) -> None:
    """U15/M6：任务 course_id「存在且在有效课程目录中」才采信。

    模型可能编造目录之外的 ID（幻觉）——非法 ID 一律置 None，
    让先修校验对它们走标题 substring 匹配降级，而不是错误关联。
    原地修改 draft（pydantic 模型未冻结，可直接赋值）。
    """
    with SessionLocal() as db:
        valid_ids = {c.course_id for c in CourseRepo.all_active(db)}
    for t in draft.all_tasks:
        if t.course_id and t.course_id not in valid_ids:
            logger.warning("任务《%s》的 course_id=%s 不在课程目录中，忽略（走标题降级）",
                           t.title, t.course_id)
            t.course_id = None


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

    # U15：模型输出的 course_id 存在且合法才采信（非法 -> None 走降级）
    filter_trusted_course_ids(draft)

    # 业务校验（BR-002/003）—— 模型说过不算，规则说了算。
    # U16/M6：课程集合解析统一走 course_service.resolve_plan_courses
    # （任务显式 course_id 优先，NULL 降级标题匹配）
    from services.course_service import resolve_plan_courses
    with SessionLocal() as db:
        chosen = resolve_plan_courses(db, draft.all_tasks)
    result = validate_plan(draft, chosen)

    return {
        "ok": result.ok,
        "plan": draft.model_dump(mode="json"),
        "errors": result.errors,
        "warnings": result.warnings,
    }
