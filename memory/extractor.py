"""记忆抽取：从文本里识别值得长期记住的信息（EDU-FR-019 + BR-013）。"""
from __future__ import annotations

from pydantic import BaseModel, Field

from chains.common import parse_json
from core.logging import get_logger
from llm.factory import get_model
from prompts.registry import render

logger = get_logger(__name__)


class MemoryCandidate(BaseModel):
    memory_type: str = Field(..., pattern="^(goal|weakness|preference)$")
    memory_key: str = Field(..., min_length=1, max_length=20)
    content: str = Field(..., min_length=2, max_length=200)
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)


def extract_candidates(text: str) -> list[MemoryCandidate]:
    """调 LLM 抽取候选记忆。返回空列表 = 没有值得记的（或抽取失败降级）。"""
    if not text or len(text.strip()) < 8:
        return []
    prompt = render("memory_extract", text=text[:2000])
    try:
        resp = get_model("extract").invoke(prompt)
        raw = parse_json(resp.text if hasattr(resp, "text") else str(resp))
    except Exception as exc:              # noqa: BLE001 —— 记忆抽取失败不影响主流程
        logger.warning("记忆抽取失败（跳过）：%s", exc)
        return []

    if not isinstance(raw, list):
        return []
    out: list[MemoryCandidate] = []
    for item in raw[:5]:
        try:
            out.append(MemoryCandidate.model_validate(item))
        except Exception:                 # noqa: BLE001 —— 单条坏数据丢掉即可
            continue
    return out
