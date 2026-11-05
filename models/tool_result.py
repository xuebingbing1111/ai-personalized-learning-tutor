"""工具统一返回结构（SRS 附录 B.1 / EDU-FR-031 / BR-009）。"""
from __future__ import annotations

import json
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class ToolError(BaseModel):
    """结构化错误：既能给用户看 message，也能给开发看 code。"""
    model_config = ConfigDict(extra="forbid")
    code: str = Field(..., description="机器可读错误码，如 NOT_FOUND / INVALID_ARGUMENT")
    message: str = Field(..., description="用户可理解的中文提示")
    detail: str | None = Field(default=None, description="开发排查用细节，不外露给用户")


class ToolResult(BaseModel, Generic[T]):
    """统一工具返回结构。★ 失败绝不被伪装成成功（EDU-BR-009）。"""
    model_config = ConfigDict(extra="forbid")

    ok: bool
    data: T | None = None
    error: ToolError | None = None
    message: str = ""

    # ---------- 构造器 ----------
    @classmethod
    def success(cls, data: T, message: str = "查询成功") -> "ToolResult[T]":
        return cls(ok=True, data=data, message=message)

    @classmethod
    def failure(cls, code: str, message: str, detail: str | None = None) -> "ToolResult[T]":
        return cls(ok=False, data=None, message=message,
                   error=ToolError(code=code, message=message, detail=detail))

    # ---------- 给模型看的文本 ----------
    def to_observation(self) -> str:
        """转成喂回模型的字符串：成功给数据，失败给明确错误，绝不模糊。"""
        if self.ok:
            return json.dumps({"success": True, "data": self.data,
                               "message": self.message},
                              ensure_ascii=False, default=str)
        return json.dumps({
            "success": False,
            "error": {"code": self.error.code,
                      "message": self.error.message} if self.error else None,
            "message": self.error.message if self.error else self.message,
            "hint": "请如实告知用户该操作失败，不要编造业务数据",
        }, ensure_ascii=False)
