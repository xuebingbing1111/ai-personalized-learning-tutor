"""记忆冲突消解：新信息 vs 旧记忆，决定 create/update/keep/ignore（EDU-FR-021）。"""
from __future__ import annotations

from pydantic import BaseModel, Field

from chains.common import parse_json
from core.logging import get_logger
from llm.factory import get_model
from prompts.registry import render

logger = get_logger(__name__)


class ReconcileDecision(BaseModel):
    action: str = Field(..., pattern="^(create|update|keep|ignore)$")
    reason: str = Field(default="", max_length=100)
    merged_content: str | None = None


def reconcile(old_content: str, new_content: str, memory_type: str,
              memory_key: str) -> ReconcileDecision:
    """LLM 判定新旧记忆关系。失败时保守降级为 keep（宁可不写，不可写错）。"""
    prompt = render(
        "memory_reconcile", old_content=old_content, new_content=new_content,
        memory_type=memory_type, memory_key=memory_key)
    try:
        resp = get_model("reconcile").invoke(prompt)
        raw = parse_json(resp.text if hasattr(resp, "text") else str(resp))
        return ReconcileDecision.model_validate(raw)
    except Exception as exc:              # noqa: BLE001
        logger.warning("冲突判定失败，保守 keep：%s", exc)
        return ReconcileDecision(action="keep", reason="判定失败，保守处理")


def should_extract(source: str) -> bool:
    """BR-013：临时信息不得写入稳定记忆。按触发源白名单过滤。"""
    return source in {"requirement_saved", "plan_confirmed", "task_done", "chat_turn"}
