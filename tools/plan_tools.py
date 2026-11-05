"""计划保存工具（EDU-FR-009 + BR-001/002/003/007）。"""
from __future__ import annotations

from core.logging import get_logger
from db.orm import SessionLocal
from db.repositories import AuditRepo, CourseRepo, PlanRepo, StudentRepo
from models.plan import LearningPlanDraft
from models.tool_result import ToolResult
from services.plan_rules import validate_plan

logger = get_logger(__name__)


def create_learning_plan_impl(student_id: str, plan: dict) -> ToolResult[dict]:
    """结构校验 + 业务校验 + 保存草稿（BR-007：确认前只能是草稿）。

    模型只能"提交草稿"；正式生效必须走确认接口（学生本人确认）。
    """
    try:
        with SessionLocal() as db:
            if StudentRepo.get_by_id(db, student_id) is None:
                return ToolResult.failure("NOT_FOUND",
                                          f"学生 {student_id} 不存在，无法为其创建计划")
            # 1) 结构校验（Pydantic，extra=forbid 拒绝多余字段）
            try:
                draft = LearningPlanDraft.model_validate(plan)
            except Exception as ve:        # noqa: BLE001
                return ToolResult.failure(
                    "INVALID_PLAN",
                    "计划结构不符合要求，请修正后重新生成",
                    detail=str(ve)[:500])

            # 2) 业务规则校验（BR-002 每日时长 / BR-003 先修关系）
            course_ids = {c.course_id for s in draft.stages
                          for t in s.tasks}
            courses = [CourseRepo.get(db, cid) for cid in course_ids]
            courses = [c for c in courses if c is not None]
            result = validate_plan(draft, courses)
            if not result.ok:
                return ToolResult.failure(
                    "BUSINESS_RULE",
                    "计划未通过业务校验：" + "；".join(result.errors),
                    detail=str(result.errors))

            # 3) 保存为草稿
            d = PlanRepo.save_draft(
                db, student_id=student_id,
                payload=draft.model_dump(mode="json"),
                warnings=result.warnings)
            AuditRepo.log(db, action="create_draft_plan", student_id=student_id,
                          actor="llm", target=d.draft_id,
                          detail=f"goal={draft.goal}")
            data = {
                "draft_id": d.draft_id,
                "goal": draft.goal,
                "date_range": f"{draft.start_date} ~ {draft.end_date}",
                "stage_count": len(draft.stages),
                "task_count": len(draft.all_tasks),
                "warnings": result.warnings,
                "next_step": "等待学生在页面上确认该计划后正式生效",
            }
            return ToolResult.success(
                data, "计划草稿已保存，等待学生确认（BR-007 两阶段流程）")
    except Exception as exc:              # noqa: BLE001
        logger.exception("create_learning_plan 执行失败")
        return ToolResult.failure("TOOL_ERROR", "计划保存失败，请稍后重试",
                                  detail=str(exc))
