"""需求解析链 v2：解析 -> 失败修复重试 -> 降级（EDU-FR-001 / 002 / BR-009）。

LCEL 结构：
    (system+user 拼接) -> model -> 解析 ParsedRequirement
                            |
                            +--> 解析失败 -> repair 提示重试 -> 再失败 -> 降级（部分字段/追问）

U11/M3 修复：解析失败后传给 _repair 的 previous_output 是【模型原始输出】，
而非学生原话——修复重试的目的是让模型看到"自己上一次输出了什么错"，
喂学生原话会让模型失去修复上下文。占位符相应改名为 model_previous_output。
"""
from __future__ import annotations

from datetime import datetime, timezone

from langchain_core.runnables import Runnable, RunnableLambda

from chains.common import parse_json
from core.logging import get_logger
from llm.factory import get_model
from models.requirement import ParsedRequirement
from prompts.registry import render

logger = get_logger(__name__)


class _ParseFailure(Exception):
    """解析失败时携带模型原始输出的内部异常（U11）。

    为什么需要它：_parse_once 内部 parse_json / model_validate 抛错后，
    调用方拿不到已生成的模型文本；包装异常把文本一并带回，
    供修复重试作为 previous_output 使用。
    """

    def __init__(self, cause: Exception, model_output: str):
        # str(self) = 底层错误信息：既用于日志，也作为 errors 喂回修复提示词
        super().__init__(str(cause))
        self.cause = cause
        self.model_output = model_output


def _today() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")


def _call_extract(user_prompt: str) -> str:
    """调用一次抽取模型并返回原始文本输出。

    参数 user_prompt：渲染好的 user 消息（解析提示词或修复提示词）。
    返回：模型原始文本（不清洗、不解析——原始输出在 U11 中必须可追溯）。
    """
    model = get_model("extract")
    resp = model.invoke([("system", render("requirement_system", today=_today())),
                         ("human", user_prompt)])
    return resp.text if hasattr(resp, "text") else str(resp)


# ---------- 第一步：解析 ----------
def _parse_once(raw_text: str) -> tuple[ParsedRequirement, str]:
    """第一次解析：返回 (结构化结果, 模型原始输出)。

    参数 raw_text：学生原话。
    返回：ParsedRequirement + 模型原始文本。
    约束：解析失败时抛 _ParseFailure（携带模型原始输出），调用方据此修复重试。
    """
    text = _call_extract(render("requirement_user", raw_text=raw_text))
    try:
        return ParsedRequirement.model_validate(parse_json(text)), text
    except Exception as exc:              # noqa: BLE001
        # U11：解析失败也要把模型原始输出带回调用方（用于修复重试）
        raise _ParseFailure(exc, text) from exc


# ---------- 第二步：修复重试（结构错误时把错误与原始输出喂回去让模型改） ----------
def _repair(previous_output: str, errors: str) -> ParsedRequirement:
    """修复重试：把上一次的模型原始输出 + 错误原因喂回模型让它修正。

    参数 previous_output：模型上一次的原始输出（U11：不是学生原话）。
    参数 errors：解析/校验失败的错误描述。
    返回：修正后的 ParsedRequirement；仍失败则抛 _ParseFailure。
    """
    prompt = render("requirement_repair", errors=errors,
                    model_previous_output=previous_output)
    text = _call_extract(prompt)
    try:
        return ParsedRequirement.model_validate(parse_json(text))
    except Exception as exc:              # noqa: BLE001
        raise _ParseFailure(exc, text) from exc


def parse_requirement(raw_text: str) -> dict:
    """入口函数：返回 ParsedRequirement 的 dict + 状态。

    教学版实现说明：这里没用纯 LCEL 管道而用函数编排，因为"把错误信息
    喂回模型重试"需要捕获上一步的异常内容 —— LCEL 的 retry 只能原样重发。
    这是生产里更常见的写法（LangGraph 的自校正循环的雏形）。
    """
    last_output = ""                      # 模型原始输出（U11：不再是学生原话）
    try:
        parsed, _text = _parse_once(raw_text)
        return _finalize(parsed, raw_text)
    except _ParseFailure as e1:
        logger.warning("需求解析第一次失败：%s", e1)
        last_output = e1.model_output     # ★ 修复重试喂模型输出，而非学生原话
        errors = str(e1)
    except Exception as e1:               # noqa: BLE001 —— 模型调用本身失败等
        logger.warning("需求解析第一次失败：%s", e1)
        errors = str(e1)                  # 无模型输出可用，传空串走降级路径

    # 修复重试
    try:
        parsed = _repair(last_output, errors)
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
