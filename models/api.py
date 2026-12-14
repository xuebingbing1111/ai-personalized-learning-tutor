"""API 请求/响应 DTO。"""
from __future__ import annotations

from datetime import date
from typing import Any, Generic, Literal, TypeVar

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
    """注册请求 DTO。

    U04/H1 安全加固：role 字段仅为兼容旧前端而保留，服务端一律静默忽略并
    强制创建 student 账号；教师账号只能由 db/seed_teacher.py 离线创建
    （仅演示账号，勿用于生产）。
    """
    name: str = Field(..., min_length=1, max_length=32)
    password: str = Field(..., min_length=6, max_length=64)
    level: str = "零基础"
    role: str = Field(default="student", pattern="^(student|teacher)$",
                      description="已废弃：注册一律创建学生账号，本字段被服务端忽略")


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


class RenameConversationIn(BaseModel):
    """会话改名请求体（R01）。

    长度约束与创建时保持一致（1~50 字）：min_length=1 拒绝空串改名，
    max_length=50 与列表项宽度匹配（前端行内输入框同步 maxlength=50）。
    """
    title: str = Field(..., min_length=1, max_length=50)


class ChatIn(BaseModel):
    """辅导对话请求。

    U22/L7：session_id 字段真正生效——请求体显式指定会话时以 body 为准，
    但服务端必须先校验该会话属于当前学生（归属校验，见 conversations.chat），
    不属于则拒绝。安全红线：永不信任请求体传入的 student_id/session_id，
    校验通过才可信。

    多模态扩展（PLAN_对话能力升级 A04/A06，全部可选，旧请求零回归）：
    - attachment_ids: 本轮要随消息发送的附件 id（≤5 个）。归属校验在
      chat 端点做（student_id 从 token 注入 + 双条件过滤），请求体传入
      的 id 不可信；
    - thinking_level: 深度思考档位（extra_body 注入推理预算）；
    - web_search: 联网搜索开关（extra_body 注入 enable_search）。
    """
    session_id: str | None = None
    message: str = Field(..., min_length=1, max_length=2000)
    attachment_ids: list[str] = Field(default_factory=list, max_length=5,
                                      description="随消息发送的附件 id（先传后绑）")
    thinking_level: Literal["off", "low", "high", "max"] = "off"
    web_search: bool = False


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


# ---------- 模型配置（PLAN_AI导师界面升级 2.2） ----------
class ModelConfigIn(BaseModel):
    """新增自配模型配置请求。

    extra=forbid：多余字段一律拒绝（防前端误传 student_id 等注入字段——
    student_id 只从 token 注入，请求体传入归属字段不可信）。
    """
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=50, description="显示名")
    model_name: str = Field(..., min_length=1, max_length=100,
                            description="模型名，如 deepseek-chat / qwen-max")
    base_url: str = Field(..., min_length=1, max_length=300,
                          description="OpenAI 兼容接口地址，必须 http(s):// 开头")
    api_key: str = Field(..., min_length=1, max_length=200)

    @field_validator("base_url")
    @classmethod
    def _check_base_url(cls, v: str) -> str:
        """base_url 必须以 http(s):// 开头（openai sdk 只接受 http 兼容地址）。"""
        v = v.strip()
        if not v.startswith(("http://", "https://")):
            raise ValueError("base_url 必须以 http:// 或 https:// 开头")
        return v


class ModelConfigUpdate(BaseModel):
    """更新自配模型配置请求：全部字段可选（只传要改的）。

    api_key 特殊语义：传【脱敏值】或【空】→ 保留原 key 不覆盖
    （前端回显的是脱敏值，用户不改 key 直接保存时不应破坏原 key）。
    """
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=50)
    model_name: str | None = Field(default=None, min_length=1, max_length=100)
    base_url: str | None = Field(default=None, min_length=1, max_length=300)
    api_key: str | None = Field(default=None, min_length=0, max_length=200)

    @field_validator("base_url")
    @classmethod
    def _check_base_url(cls, v: str | None) -> str | None:
        """同 ModelConfigIn：非空时必须 http(s):// 开头；None 表示不改。"""
        if v is None:
            return v
        v = v.strip()
        if not v.startswith(("http://", "https://")):
            raise ValueError("base_url 必须以 http:// 或 https:// 开头")
        return v


class ModelConfigOut(BaseModel):
    """模型配置响应：api_key 一律为脱敏值（sk-**** + 末 4 位）。"""
    config_id: str
    name: str
    model_name: str
    base_url: str
    api_key: str          # 已脱敏（mask_key 处理后）
    is_active: bool
    created_at: str
    updated_at: str
