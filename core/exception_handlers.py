"""全局异常处理器（EDU-NFR-007：明确错误码与提示，不得裸抛堆栈）。"""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from core.errors import AppError, ErrorCode
from core.logging import get_logger

logger = get_logger(__name__)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError):
        logger.warning("AppError", extra={"code": int(exc.code),
                                          "user_message": exc.message,
                                          "err_detail": exc.detail})
        return JSONResponse(
            status_code=exc.http_status,
            content={"code": int(exc.code), "message": exc.message, "data": None},
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(x) for x in first.get("loc", []) if x != "body")
        msg = f"请求参数不合法：{loc} {first.get('msg', '')}".strip()
        return JSONResponse(
            status_code=422,
            content={"code": int(ErrorCode.INVALID_ARGUMENT), "message": msg, "data": None},
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        # 未预期异常：日志里留全栈，返回给用户的只有统一话术（不泄露内部细节）
        logger.exception("未处理异常 %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"code": int(ErrorCode.INTERNAL_ERROR),
                     "message": "服务器内部错误，请稍后重试或联系管理员", "data": None},
        )
