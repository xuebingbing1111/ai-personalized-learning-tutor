"""统一错误码与业务异常（EDU-NFR-007：明确错误码 + 用户可理解提示，不得裸抛堆栈）。"""
from __future__ import annotations

from enum import IntEnum


class ErrorCode(IntEnum):
    OK = 0
    # 1xxx 参数与校验
    INVALID_ARGUMENT = 1001
    MISSING_REQUIRED_FIELD = 1002
    MODEL_OUTPUT_INVALID = 1003
    # 2xxx 权限与会话
    UNAUTHORIZED = 2001
    FORBIDDEN = 2002
    NOT_FOUND = 2003
    # 3xxx 业务规则
    BUSINESS_RULE_VIOLATION = 3001
    # 4xxx 外部依赖
    TOOL_ERROR = 4001
    LLM_ERROR = 4002
    DB_ERROR = 4003
    # 5xxx 未知
    INTERNAL_ERROR = 5000


class AppError(Exception):
    """所有可预期错误的基类：带错误码 + 可直接展示给用户的中文提示。"""

    code: ErrorCode = ErrorCode.INTERNAL_ERROR
    http_status: int = 400

    def __init__(self, message: str, *, detail: str | None = None,
                 code: ErrorCode | None = None, http_status: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail
        if code is not None:
            self.code = code
        if http_status is not None:
            self.http_status = http_status


class NotFoundError(AppError):
    code = ErrorCode.NOT_FOUND
    http_status = 404


class ForbiddenError(AppError):
    code = ErrorCode.FORBIDDEN
    http_status = 403


class UnauthorizedError(AppError):
    code = ErrorCode.UNAUTHORIZED
    http_status = 401


class BusinessRuleError(AppError):
    code = ErrorCode.BUSINESS_RULE_VIOLATION
    http_status = 422


class ModelOutputError(AppError):
    code = ErrorCode.MODEL_OUTPUT_INVALID
    http_status = 502


class LLMError(AppError):
    code = ErrorCode.LLM_ERROR
    http_status = 503
