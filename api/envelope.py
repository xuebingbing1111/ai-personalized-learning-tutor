"""统一响应信封工具。"""
from __future__ import annotations

from typing import Any

from models.api import Envelope


def ok(data: Any = None, message: str = "ok") -> dict:
    return Envelope(code=0, message=message, data=data).model_dump()


def page(items: list[Any]) -> dict:
    return ok({"items": items, "total": len(items)})
