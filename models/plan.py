"""学习计划模型（EDU-FR-009 + BR-001/002）。"""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict, Field, model_validator

from models.enums import TaskStatus


class PlanTask(BaseModel):
    """单个学习任务（对应 learning_task 表一行）。"""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(..., min_length=2, max_length=100, description="任务标题")
    due_date: date = Field(..., description="计划完成日期")
    planned_minutes: int = Field(..., ge=5, le=480, description="预计时长（分钟）")
    stage: str = Field(..., min_length=1, max_length=50, description="所属阶段")
    completion_criteria: str = Field(
        default="", max_length=200, description="完成标准（EDU-FR-009 明确要求）")
    # U15/M6：模型按课程目录输出的课程 ID；可空（旧数据/未提供时为 None，
    # 先修校验走标题匹配降级）。合法性（是否在目录中）由 plan_chain 过滤
    course_id: str | None = Field(default=None, max_length=64,
                                  description="关联课程 ID（必须来自课程目录，可为空）")
    status: TaskStatus = TaskStatus.NOT_STARTED


class PlanStage(BaseModel):
    """阶段（EDU-FR-009：阶段、日期、学习任务、预计时长和完成标准）。"""
    model_config = ConfigDict(extra="forbid")

    stage_name: str = Field(..., min_length=1, max_length=50)
    start_date: date
    end_date: date
    goal: str = Field(..., max_length=200)
    tasks: list[PlanTask] = Field(default_factory=list)

    @model_validator(mode="after")
    def _dates_ok(self) -> "PlanStage":
        if self.end_date < self.start_date:
            raise ValueError(f"阶段 {self.stage_name} 的结束日期早于开始日期")
        for t in self.tasks:
            if not (self.start_date <= t.due_date <= self.end_date):
                raise ValueError(
                    f"任务《{t.title}》的日期 {t.due_date} 不在阶段 "
                    f"{self.start_date}~{self.end_date} 区间内")
        return self


class LearningPlanDraft(BaseModel):
    """计划草稿（BR-007：确认前只能是草稿）。"""
    model_config = ConfigDict(extra="forbid")

    goal: str = Field(..., min_length=2, max_length=200)
    start_date: date
    end_date: date
    daily_minutes: int = Field(..., ge=15, le=720)
    stages: list[PlanStage] = Field(..., min_length=1, max_length=12)

    @model_validator(mode="after")
    def _structure_ok(self) -> "LearningPlanDraft":
        if self.end_date <= self.start_date:
            raise ValueError("计划结束日期必须晚于开始日期")
        if not any(s.tasks for s in self.stages):
            raise ValueError("计划至少要有一个学习任务（EDU-BR-001）")
        # 阶段不能重叠
        ordered = sorted(self.stages, key=lambda s: s.start_date)
        for prev, cur in zip(ordered, ordered[1:]):
            if cur.start_date < prev.end_date:
                raise ValueError(f"阶段 {prev.stage_name} 与 {cur.stage_name} 日期重叠")
        return self

    # ---------- 派生量 ----------
    @property
    def all_tasks(self) -> list[PlanTask]:
        return [t for s in self.stages for t in s.tasks]

    def minutes_per_day(self) -> dict[str, int]:
        """每天的任务总时长，用于 BR-002 校验。"""
        acc: dict[str, int] = {}
        for t in self.all_tasks:
            key = t.due_date.isoformat()
            acc[key] = acc.get(key, 0) + t.planned_minutes
        return acc


class PlanValidationResult(BaseModel):
    """业务校验结果（BR-002/003/007）。"""
    ok: bool
    errors: list[str] = Field(default_factory=list)     # 必须修正
    warnings: list[str] = Field(default_factory=list)   # 提示学生调整即可
