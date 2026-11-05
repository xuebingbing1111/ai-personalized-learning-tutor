"""把 SRS 第 5 章的业务规则写成可测试的函数（BR-001/002/003/007）。"""
from __future__ import annotations

from models.plan import LearningPlanDraft, PlanValidationResult


def validate_daily_minutes(plan: LearningPlanDraft) -> tuple[list[str], list[str]]:
    """EDU-BR-002：每日任务时长总和不得超过学生设定的每日可用时长。"""
    errors, warnings = [], []
    for day, minutes in sorted(plan.minutes_per_day().items()):
        if minutes > plan.daily_minutes:
            errors.append(
                f"{day} 任务总时长 {minutes} 分钟，超过每日可用 {plan.daily_minutes} 分钟，"
                f"请减少当日任务或延长计划周期")
        elif minutes > plan.daily_minutes * 0.9:
            warnings.append(f"{day} 任务已占用每日可用时长的 90% 以上，注意留出缓冲")
    return errors, warnings


def validate_prerequisites(plan: LearningPlanDraft, courses: list) -> tuple[list[str], list[str]]:
    """EDU-BR-003：课程安排应遵循已配置的先修关系。

    courses: 命中且存在于计划中的 Course ORM 对象列表。
    判定：某课程在计划里时，它的每个先修课程必须也出现在课程集合中。
    """
    errors, warnings = [], []
    chosen = {c.course_id: c for c in courses}
    for c in courses:
        for pre in c.prerequisite_list:
            if pre not in chosen:
                errors.append(
                    f"课程《{c.name}》需要先修《{pre}》，但计划中未包含该先修课程")
    return errors, warnings


def validate_plan(plan: LearningPlanDraft, courses: list | None = None) -> PlanValidationResult:
    """统一入口：所有规则跑一遍，汇总结果（EDU-BR-007 保存前的业务校验）。"""
    errors, warnings = validate_daily_minutes(plan)
    if courses:
        e2, w2 = validate_prerequisites(plan, courses)
        errors += e2
        warnings += w2
    return PlanValidationResult(ok=not errors, errors=errors, warnings=warnings)
