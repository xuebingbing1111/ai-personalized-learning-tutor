"""大模型工厂：统一入口，多厂家切换（EDU-NFR-005）。

用法（按用途取不同温度的实例）：
    from llm.factory import get_model
    get_model("extract")   # 需求解析 / 记忆抽取（温度 0.0）
    get_model("plan")      # 计划生成（0.3）
    get_model("chat")      # 学习辅导对话（0.7）

自配模型（PLAN_AI导师界面升级 M06）：
    build_custom_model(cfg)  # 按学生配置构造 chat 用模型，失败明确报错

extra_body 透传（PLAN_对话能力升级 A06）：
    get_model("chat", extra_body={"enable_search": True})
    build_custom_model(cfg, extra_body={"enable_thinking": True, ...})
    # OpenAI 兼容扩展参数通道：百炼（enable_thinking/enable_search）、
    # DeepSeek 等厂家的非标准参数经 request body 的顶层扩展字段下发——
    # 这是各兼容端点的通用注入方式；不支持的模型会返回明确参数错误，
    # 由 chat 端点包装为 4006/4007 业务错误（绝不静默忽略）。
"""
from __future__ import annotations

import json
from functools import lru_cache

from langchain_openai import ChatOpenAI

from core.config import settings
from core.errors import ModelConfigError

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
           temperature: float, timeout: int, max_retries: int,
           extra_body_json: str = "") -> ChatOpenAI:
    """按参数构造并缓存实例（lru_cache 需要参数可哈希，故意用扁平参数）。

    extra_body_json：extra_body dict 的 JSON 序列化（dict 不可哈希，转字符串
    才能进缓存键；空串 = 无扩展参数）。
    """
    extra_body = json.loads(extra_body_json) if extra_body_json else None
    return ChatOpenAI(
        model=model_name,
        base_url=base_url,
        api_key=api_key,
        temperature=temperature,
        timeout=timeout,
        max_retries=max_retries,
        extra_body=extra_body,   # OpenAI 兼容扩展参数通道（None 时不注入）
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
              timeout: int | None = None, max_retries: int = 2,
              extra_body: dict | None = None) -> ChatOpenAI:
    """获取 LLM 实例。

    Args:
        purpose: extract / reconcile / plan / chat / default，决定默认温度与超时
        provider: 覆盖 .env 里的 LLM_PROVIDER
        model_name: 覆盖默认模型名
        temperature: 直接指定温度（优先级最高）
        timeout: 直接指定超时秒数（不传则按用途取 PURPOSE_TIMEOUT）
        extra_body: OpenAI 兼容扩展参数（如 enable_thinking/enable_search），
                    原样透传给 ChatOpenAI；None 表示不注入（A06）
    """
    prov = (provider or settings.llm_provider).strip().lower()
    m, b, k = _conf_of(prov)
    temp = temperature if temperature is not None else TEMPERATURE.get(purpose, 0.2)
    tmo = timeout if timeout is not None else PURPOSE_TIMEOUT.get(purpose, 60)
    # dict 转稳定 JSON 字符串作缓存键（键序固定，同参数命中同一缓存条目）
    eb_json = json.dumps(extra_body, sort_keys=True) if extra_body else ""
    return _build(prov, model_name or m, b, k, temp, tmo, max_retries, eb_json)


# 常用实例（懒加载：真正被调用时才创建，避免 import 阶段就校验 key）
def extract_model() -> ChatOpenAI:
    return get_model("extract")


def plan_model() -> ChatOpenAI:
    return get_model("plan")


def chat_model() -> ChatOpenAI:
    return get_model("chat")


def build_custom_model(cfg, extra_body: dict | None = None) -> ChatOpenAI:
    """按学生自配配置构造 AI 导师对话用模型（PLAN_AI导师界面升级 M06）。

    Args:
        cfg: ModelConfig ORM 对象（model_name / base_url / api_key 必填）。
        extra_body: OpenAI 兼容扩展参数（A06：thinking/search 注入通道）。

    Returns:
        ChatOpenAI 实例（参数对齐 chat 用途取值：温度 0.7、超时 120s、重试 2 次）。

    Raises:
        ModelConfigError：构造参数非法（错误码 4005「模型配置无效」）。

    设计约束【绝不静默回退】：配置非法时明确报错而不是回退系统默认模型——
    否则用户会误以为自己在用自配模型（PLAN 2.3 拍板）。网络不通/Key 无效
    等【运行期】失败由既有异常链兜底（chat 端点统一转 LLMError），本函数
    只做【构造期】参数校验。
    """
    model_name = (cfg.model_name or "").strip() if cfg is not None else ""
    api_key = (cfg.api_key or "").strip() if cfg is not None else ""
    base_url = (cfg.base_url or "").strip() if cfg is not None else ""

    # 构造期校验：三要素缺一不可（历史脏数据可能绕过 API 层校验，这里兜底）
    if not model_name or not api_key:
        raise ModelConfigError("模型配置无效：模型名或 API Key 缺失，请检查模型配置")
    if not base_url.startswith(("http://", "https://")):
        # 与 API 层 DTO 校验同规则（openai sdk 只接受 http 兼容地址）
        raise ModelConfigError("模型配置无效：Base URL 必须以 http(s):// 开头，请检查模型配置")

    # 不缓存：每学生配置不同且可能随时修改，按调用即时构造（chat 一轮一次，开销可忽略）
    return ChatOpenAI(
        model=model_name,
        base_url=base_url,
        api_key=api_key,
        temperature=TEMPERATURE["chat"],        # 0.7：与系统默认 chat 一致
        timeout=PURPOSE_TIMEOUT["chat"],        # 120s：带工具轮的对话可能多轮往返
        max_retries=2,
        extra_body=extra_body or None,          # A06：扩展参数透传（None 不注入）
    )
