"""需求解析链 v2：解析 -> 失败修复重试 -> 降级（EDU-FR-001 / 002 / BR-009）。

LCEL 结构：
    (system+user 拼接) -> model -> 解析 ParsedRequirement
                            |
                            +--> 解析失败 -> repair 提示重试 -> 再失败 -> 降级（部分字段/追问）
"""
from __future__ import annotations

from datetime import datetime, timezone

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable, RunnableLambda

from chains.common import parse_json
from core.logging import get_logger
from llm.factory import get_model
from models.requirement import ParsedRequirement
from prompts.registry import render

logger = get_logger(__name__)


def _today() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")


# ---------- 第一步：解析 ----------
def _parse_once(raw_text: str) -> ParsedRequirement:
    model = get_model("extract")
    system = render("requirement_system", today=_today())
    user = render("requirement_user", raw_text=raw_text)
    resp = model.invoke([("system", system), ("human", user)])
    text = resp.text if hasattr(resp, "text") else str(resp)
    obj = parse_json(text)
    return ParsedRequirement.model_validate(obj)


# ---------- 第二步：修复重试（结构错误时把错误喂回去让模型改） ----------
def _repair(raw_text: str, previous_output: str, errors: str) -> ParsedRequirement:
    model = get_model("extract")
    prompt = render("requirement_repair", errors=errors,
                    previous_output=previous_output)
    resp = model.invoke([("system", render("requirement_system", today=_today())),
                         ("human", prompt)])
    text = resp.text if hasattr(resp, "text") else str(resp)
    obj = parse_json(text)
    return ParsedRequirement.model_validate(obj)


def parse_requirement(raw_text: str) -> dict:
    """入口函数：返回 ParsedRequirement 的 dict + 状态。

    教学版实现说明：这里没用纯 LCEL 管道而用函数编排，因为"把错误信息
    喂回模型重试"需要捕获上一步的异常内容 —— LCEL 的 retry 只能原样重发。
    这是生产里更常见的写法（LangGraph 的自校正循环的雏形）。
    """
    last_output = ""
    try:
        parsed = _parse_once(raw_text)
        return _finalize(parsed, raw_text)
    except Exception as e1:               # noqa: BLE001
        logger.warning("需求解析第一次失败：%s", e1)
        last_output = str(raw_text)

    # 修复重试
    try:
        parsed = _repair(raw_text, last_output, str(e1))
        return _finalize(parsed, raw_text)
    except Exception as e2:               # noqa: BLE001
        logger.error("需求解析修复重试仍失败：%s", e2)
        # 降级：返回空结果 + 追问所有字段（BR-009：失败明确告知，不装成功）
        parsed = ParsedRequirement()
        return _finalize(parsed, raw_text,
                         degraded=True, reason=f"模型解析失败：{e2}")


def _finalize(parsed: ParsedRequirement, raw_text: str,
              degraded: bool = False, reason: str | None = None) -> dict:
    missing = parsed.missing_fields()
    follow_up = None
    if missing:
        names = {"learning_goal": "你想学会什么（学习目标）",
                 "current_level": "你现在的基础怎么样",
                 "target_date": "希望在什么日期前完成",
                 "daily_minutes": "每天大概能学多久（分钟）"}
        asks = "；".join(names.get(f, f) for f in missing)
        follow_up = f"为了帮你定计划，还想确认几件事：{asks}。"
    return {
        "parsed": parsed.model_dump(mode="json"),
        "missing_fields": missing,
        "follow_up_question": follow_up,
        "raw_input": raw_text,
        "degraded": degraded,
        "reason": reason,
    }


# 兼容教程里的 LCEL 版本（被 Runnable 调用时也能用）
def as_runnable() -> Runnable:
    return RunnableLambda(lambda raw: parse_requirement(str(raw)))


def build_chain() -> Runnable:
    """与教程保持一致的构建入口。"""
    return as_runnable()
