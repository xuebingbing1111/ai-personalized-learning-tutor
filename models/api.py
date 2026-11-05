"""API 请求/响应 DTO。"""
from __future__ import annotations

from datetime import date
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

from models.enums import MemoryType, TaskStatus

T = TypeVar("T")


class Envelope(BaseModel, Generic[T]):
    """统一返回信封：前端只需判断 code。"""
    code: int = 0
    message: str = "ok"
    data: T | None = None


# ---------- 认证 ----------
class RegisterIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=32)
    password: str = Field(..., min_length=6, max_length=64)
    level: str = "零基础"
    role: str = Field(default="student", pattern="^(student|teacher)$")


class LoginIn(BaseModel):
    name: str
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    student_id: str
    name: str
    role: str


# ---------- 需求 ----------
class ParseRequirementIn(BaseModel):
    text: str = Field(..., min_length=2, max_length=1000, description="学生原话")
    session_id: str | None = None


class SaveRequirementIn(BaseModel):
    learning_goal: str
    current_level: str
    target_date: date
    daily_minutes: int = Field(ge=15, le=720)
    weak_topics: list[str] = Field(default_factory=list)
    raw_input: str | None = None

    @field_validator("weak_topics")
    @classmethod
    def _clean_topics(cls, v: list[str]) -> list[str]:
        """去空、去重（大小写不敏感）—— 与 LearningRequirement 同规则。"""
        seen, out = set(), []
        for item in v:
            t = item.strip()
            if t and t.lower() not in seen:
                seen.add(t.lower())
                out.append(t[:50])
        return out


# ---------- 计划 ----------
class GeneratePlanIn(BaseModel):
    requirement_id: str | None = None
    preference_note: str | None = Field(default=None, max_length=200)


class AdjustPlanIn(BaseModel):
    reason: str = Field(..., min_length=2, max_length=200, description="调整原因（延期/改目标）")
    new_target_date: date | None = None
    new_daily_minutes: int | None = Field(default=None, ge=15, le=720)


class ConfirmPlanIn(BaseModel):
    plan_payload: dict[str, Any] = Field(..., description="前端确认后的计划内容（可微调）")


# ---------- 任务 ----------
class UpdateTaskStatusIn(BaseModel):
    status: TaskStatus


class DeferTaskIn(BaseModel):
    new_due_date: date
    reason: str | None = Field(default=None, max_length=200)


# ---------- 会话 ----------
class CreateConversationIn(BaseModel):
    title: str | None = Field(default=None, max_length=50)


class ChatIn(BaseModel):
    # session_id 在 URL 路径中；body 里允许缺省（前端也可带上，以路径为准）
    session_id: str | None = None
    message: str = Field(..., min_length=1, max_length=2000)


class ChatOut(BaseModel):
    session_id: str
    answer: str
    used_memories: list[dict] = Field(default_factory=list)   # 便于调试"记忆有没有生效"
    tool_calls: list[dict] = Field(default_factory=list)
    elapsed_ms: int = 0


# ---------- 记忆 ----------
class MemoryIn(BaseModel):
    memory_type: MemoryType
    memory_key: str = Field(..., min_length=1, max_length=64)
    content: str = Field(..., min_length=1, max_length=1000)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class MemorySearchIn(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    memory_type: MemoryType | None = None
    top_k: int = Field(default=5, ge=1, le=20)
