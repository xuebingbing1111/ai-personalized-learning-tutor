"""大模型工厂：统一入口，多厂家切换（EDU-NFR-005）。

用法（按用途取不同温度的实例）：
    from llm.factory import get_model
    get_model("extract")   # 需求解析 / 记忆抽取（温度 0.0）
    get_model("plan")      # 计划生成（0.3）
    get_model("chat")      # 学习辅导对话（0.7）
"""
from __future__ import annotations

from functools import lru_cache

from langchain_openai import ChatOpenAI

from core.config import settings

# 用途 -> 温度（解析类要稳，聊天类要自然）
TEMPERATURE = {
    "extract": 0.0,      # 需求解析 / 记忆抽取
    "reconcile": 0.0,    # 记忆冲突判定
    "plan": 0.3,         # 计划生成
    "chat": 0.7,         # 学习辅导
    "default": 0.2,
}

# 用途 -> 默认超时秒数（计划生成输出最长的 JSON，需要更长等待）
PURPOSE_TIMEOUT = {
    "extract": 60,
    "reconcile": 60,
    "plan": 300,         # 实测 qwen3.8-max 生成完整计划 > 60s
    "chat": 120,         # 带工具轮的对话可能多轮往返
    "default": 60,
}


@lru_cache(maxsize=16)
def _build(provider: str, model_name: str, base_url: str, api_key: str,
           temperature: float, timeout: int, max_retries: int) -> ChatOpenAI:
    """按参数构造并缓存实例（lru_cache 需要参数可哈希，故意用扁平参数）。"""
    return ChatOpenAI(
        model=model_name,
        base_url=base_url,
        api_key=api_key,
        temperature=temperature,
        timeout=timeout,
        max_retries=max_retries,
    )


def _conf_of(provider: str) -> tuple[str, str, str]:
    table = {
        "deepseek": (settings.deepseek_model, settings.deepseek_base_url,
                     settings.deepseek_api_key),
        "ark": (settings.ark_model, settings.ark_base_url, settings.ark_api_key),
        "aliyun": (settings.dashscope_model, settings.dashscope_base_url,
                   settings.dashscope_api_key),
    }
    if provider not in table:
        raise ValueError(f"未知厂家 {provider!r}，可选 {list(table)}")
    m, b, k = table[provider]
    if not k:
        raise RuntimeError(f"厂家 {provider} 的 API Key 未配置，请检查 .env")
    return m, b, k


def get_model(purpose: str = "default", *, provider: str | None = None,
              model_name: str | None = None, temperature: float | None = None,
              timeout: int | None = None, max_retries: int = 2) -> ChatOpenAI:
    """获取 LLM 实例。

    Args:
        purpose: extract / reconcile / plan / chat / default，决定默认温度与超时
        provider: 覆盖 .env 里的 LLM_PROVIDER
        model_name: 覆盖默认模型名
        temperature: 直接指定温度（优先级最高）
        timeout: 直接指定超时秒数（不传则按用途取 PURPOSE_TIMEOUT）
    """
    prov = (provider or settings.llm_provider).strip().lower()
    m, b, k = _conf_of(prov)
    temp = temperature if temperature is not None else TEMPERATURE.get(purpose, 0.2)
    tmo = timeout if timeout is not None else PURPOSE_TIMEOUT.get(purpose, 60)
    return _build(prov, model_name or m, b, k, temp, tmo, max_retries)


# 常用实例（懒加载：真正被调用时才创建，避免 import 阶段就校验 key）
def extract_model() -> ChatOpenAI:
    return get_model("extract")


def plan_model() -> ChatOpenAI:
    return get_model("plan")


def chat_model() -> ChatOpenAI:
    return get_model("chat")
