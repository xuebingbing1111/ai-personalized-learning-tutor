"""链公共件：JSON 清洗 / 解析、重试、降级（EDU-FR-026 / BR-009）。

被 chains 和 memory 共用 —— 它不 import 任何业务模块，避免循环依赖。
"""
from __future__ import annotations

import json
import re
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


def clean_json_text(text: str) -> str:
    """剥掉模型输出里常见的杂物：```json 围栏、前后闲话。"""
    t = (text or "").strip()
    # 代码围栏 ```json ... ```
    fence = re.search(r"```(?:json)?\s*(.*?)```", t, re.DOTALL)
    if fence:
        t = fence.group(1).strip()
    # 找到第一个 { 或 [ 到最后一个 } 或 ]
    first = min((i for i in (t.find("{"), t.find("[")) if i >= 0), default=-1)
    last = max((i for i in (t.rfind("}"), t.rfind("]")) if i >= 0), default=-1)
    if first >= 0 and last > first:
        t = t[first:last + 1]
    return t


def parse_json(text: str) -> Any:
    """尽力把模型输出解析成 JSON；失败抛 ValueError（调用方决定重试还是降级）。"""
    cleaned = clean_json_text(text)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise ValueError(f"模型输出不是合法 JSON：{e.msg}（位置 {e.pos}）") from e


def parse_model(text: str, model_cls: type[T]) -> T:
    """解析并校验成 Pydantic 模型；失败抛 ValueError（含校验错误摘要）。"""
    obj = parse_json(text)
    try:
        return model_cls.model_validate(obj)
    except ValidationError as ve:
        msgs = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}"
            for e in ve.errors(include_url=False))
        raise ValueError(f"结构校验未通过：{msgs}") from ve


def step_logger(name: str):
    """简单步骤计时/打点（教程里教的可观测性最小实现）。"""
    from core.logging import get_logger
    from core.timing import timer
    logger = get_logger(name)

    def log(step: str, **kv):
        logger.info("step=%s %s", step, " ".join(f"{k}={v}" for k, v in kv.items()))
    return logger, timer


class ChainFallback:
    """降级结果容器：链失败时给接口层一个结构化的"为什么失败"。"""

    def __init__(self, chain_name: str, reason: str):
        self.chain_name = chain_name
        self.reason = reason

    def to_dict(self) -> dict:
        return {"fallback": True, "chain": self.chain_name, "reason": self.reason}
