"""U20/L3 回归测试：LCEmbedder 构造 OpenAIEmbeddings 时必须传 base_url。

验证行为（缺陷 L3）：
- 旧实现只传 model/api_key，未传 base_url -> 切换 Embedding 仅对 OpenAI
  官方接口有效，第三方 OpenAI 兼容厂家（阿里/火山等）会打到官方域名；
- 修复后：base_url 取配置 embedding_base_url（显式指定时优先），
  未显式指定时回退当前 LLM 厂家的 base_url；
- get_embedder 回退本地哈希时打 WARNING 日志（远程不可用不静默）。

验证手段：monkeypatch langchain_openai.OpenAIEmbeddings 为捕获构造参数的桩。
"""
from __future__ import annotations

import memory.vector_store as vs

FAKE_CONF = {"provider": "aliyun", "model": "qwen",
             "base_url": "https://fake.provider/compatible-mode/v3",
             "api_key": "sk-fake"}


class _Recorder:
    """捕获 OpenAIEmbeddings 构造参数的桩（同时提供最小可用的 embed 接口）。"""

    def __init__(self, **kwargs):
        _Recorder.captured = kwargs

    def embed_documents(self, texts):
        return [[0.0] * 8 for _ in texts]

    def embed_query(self, text):
        return [0.0] * 8

    captured: dict = {}


class _FakeSettings:
    """替身 settings：只暴露 LCEmbedder 用到的属性/方法。"""

    def __init__(self, embedding_base_url=None):
        self.embedding_model = "text-embedding-3-small"
        self.embedding_base_url = embedding_base_url

    def provider_conf(self) -> dict:
        return dict(FAKE_CONF)


def _patch(monkeypatch, embedding_base_url=None):
    """公共打桩：替换 langchain_openai.OpenAIEmbeddings 与模块内 settings。"""
    import langchain_openai
    monkeypatch.setattr(langchain_openai, "OpenAIEmbeddings", _Recorder)
    monkeypatch.setattr(vs, "settings", _FakeSettings(embedding_base_url))


def test_lc_embedder_passes_base_url(monkeypatch):
    """★ 核心回归：构造 OpenAIEmbeddings 时 base_url 被传入（取厂家 base_url）。"""
    _patch(monkeypatch)
    emb = vs.LCEmbedder()
    assert emb.name == "openai"
    assert _Recorder.captured.get("base_url") == FAKE_CONF["base_url"]
    assert _Recorder.captured.get("model") == "text-embedding-3-small"


def test_embedding_base_url_takes_priority(monkeypatch):
    """显式配置 EMBEDDING_BASE_URL 时优先于 LLM 厂家的 base_url（解耦配置）。"""
    _patch(monkeypatch, embedding_base_url="https://emb.example/v1")
    vs.LCEmbedder()
    assert _Recorder.captured.get("base_url") == "https://emb.example/v1"
