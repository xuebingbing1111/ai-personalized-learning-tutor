"""学习需求模型（EDU-FR-004 / SRS 表 4-2 字段逐条落地）。"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _today() -> date:
    return datetime.now(timezone.utc).astimezone().date()


class LearningRequirement(BaseModel):
    """学习需求结构（SRS 表 4-2）。

    双重身份：① LLM 结构化输出的目标 Schema；② 接口请求/响应 DTO。
    """

    model_config = ConfigDict(
        extra="forbid",          # 模型多返回字段 -> 直接报错，不静默吞掉
        str_strip_whitespace=True,
    )

    student_id: str = Field(..., min_length=1, max_length=64, description="学生唯一标识")
    learning_goal: str = Field(..., min_length=2, max_length=200, description="学习目标")
    current_level: str = Field(..., min_length=1, max_length=200, description="当前基础水平")
    target_date: date = Field(..., description="目标完成日期")
    daily_minutes: int = Field(..., ge=15, le=720, description="每日可投入学习时长（分钟）")
    weak_topics: list[str] = Field(default_factory=list, max_length=20,
                                   description="已知薄弱知识点")

    # ---------- 字段约束校验（EDU-FR-028） ----------
    @field_validator("weak_topics")
    @classmethod
    def _clean_topics(cls, v: list[str]) -> list[str]:
        """去空、去重、限长 —— 模型常返回 ['', ' ', 'Python', 'python'] 这类脏数据。"""
        seen, out = set(), []
        for item in v:
            t = item.strip()
            if t and t.lower() not in seen:
                seen.add(t.lower())
                out.append(t[:50])
        return out

    @field_validator("target_date")
    @classmethod
    def _future_date(cls, v: date) -> date:
        if v < _today():
            raise ValueError(f"目标完成日期 {v} 早于今天，请重新确认")
        return v

    @model_validator(mode="after")
    def _period_reasonable(self) -> "LearningRequirement":
        days = (self.target_date - _today()).days
        if days < 3:
            raise ValueError("计划周期少于 3 天，无法生成有意义的阶段化计划")
        if days > 730:
            raise ValueError("计划周期超过 2 年，请拆分为多个阶段目标")
        return self


class RequirementPatch(BaseModel):
    """EDU-FR-003：学生可以修改学习目标、截止日期或每日学习时间。"""
    model_config = ConfigDict(extra="forbid")

    learning_goal: str | None = Field(default=None, min_length=2, max_length=200)
    current_level: str | None = None
    target_date: date | None = None
    daily_minutes: int | None = Field(default=None, ge=15, le=720)
    weak_topics: list[str] | None = None


class ParsedRequirement(BaseModel):
    """需求解析链的原始产物：允许字段缺失，交给 FR-002 的"追问"逻辑处理。"""

    model_config = ConfigDict(extra="ignore")

    learning_goal: str | None = None
    current_level: str | None = None
    target_date: date | None = None
    daily_minutes: int | None = None
    weak_topics: list[str] = Field(default_factory=list)

    # 必填项清单（EDU-FR-002）
    REQUIRED: ClassVar[tuple[str, ...]] = (
        "learning_goal", "current_level", "target_date", "daily_minutes")

    def missing_fields(self) -> list[str]:
        """返回缺失的必填字段名，供接口层生成追问话术。"""
        return [f for f in self.REQUIRED if getattr(self, f) in (None, "", [])]

    def is_complete(self) -> bool:
        return not self.missing_fields()


class RequirementParsedOut(BaseModel):
    """`POST /requirements/parse` 的响应：解析结果 + 是否需要追问。"""
    parsed: ParsedRequirement
    missing_fields: list[str]
    follow_up_question: str | None      # 需要追问时给出话术（EDU-FR-002）
    raw_input: str
