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
    FILE_TYPE_NOT_SUPPORTED = 3002   # 附件类型不在白名单（PLAN_对话能力升级 A02）
    FILE_PARSE_FAILED = 3003         # 文档解析失败（PLAN_对话能力升级 A03）
    # 4xxx 外部依赖
    TOOL_ERROR = 4001
    LLM_ERROR = 4002
    DB_ERROR = 4003
    MODEL_CONFIG_INVALID = 4005   # 学生自配模型配置无效（PLAN_AI导师界面升级 M06）
    WEB_SEARCH_NOT_SUPPORTED = 4006   # 当前模型不支持联网搜索（A06）
    THINKING_NOT_SUPPORTED = 4007     # 当前模型不支持深度思考（A06）
    VISION_NOT_SUPPORTED = 4008       # 当前模型不支持图片输入（A05）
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


class ModelConfigError(AppError):
    """学生自配模型配置无效（构造 ChatOpenAI 失败时明确报错，绝不静默回退）。"""
    code = ErrorCode.MODEL_CONFIG_INVALID
    http_status = 400


# ---------------------------------------------------- 附件与模型能力（PLAN_对话能力升级）
class FileTypeUnsupportedError(AppError):
    """上传文件类型不在白名单（3002，http 422）。"""
    code = ErrorCode.FILE_TYPE_NOT_SUPPORTED
    http_status = 422


class DocumentParseError(AppError):
    """文档解析失败（3003，http 422）——绝不静默返回空串。"""
    code = ErrorCode.FILE_PARSE_FAILED
    http_status = 422


class WebSearchNotSupportedError(AppError):
    """当前模型不支持联网搜索（4006，http 400，ModelConfigError 风格）。"""
    code = ErrorCode.WEB_SEARCH_NOT_SUPPORTED
    http_status = 400


class ThinkingNotSupportedError(AppError):
    """当前模型不支持深度思考（4007，http 400）。"""
    code = ErrorCode.THINKING_NOT_SUPPORTED
    http_status = 400


class VisionNotSupportedError(AppError):
    """当前模型不支持图片输入（4008，http 400）。"""
    code = ErrorCode.VISION_NOT_SUPPORTED
    http_status = 400
