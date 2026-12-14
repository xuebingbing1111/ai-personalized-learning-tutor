"""向量化存储：Embedder 抽象 + 本地哈希实现 + 远程 OpenAI 兼容实现（EDU-FR-020）。

设计（教学版，零外部服务依赖）：
- LocalHashEmbedder：纯本地、确定性、离线可用。中文按字 n-gram 哈希进桶。
  语义相近的句子会命中相近的 n-gram 桶，用于演示"语义检索"是够用的。
- LCEmbedder：embedding_provider=openai 时启用，走任何 OpenAI 兼容接口。
- 向量本体存在 user_memory.embedding 列（JSON 数组），检索时内存中算余弦。
"""
from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Iterable

from core.config import settings


# ------------------------------------------------------------------ 分词
def _ngrams(text: str, n: int = 2) -> list[str]:
    """中文按字 n-gram，英文按小写单词。"""
    t = re.sub(r"\s+", " ", (text or "").strip().lower())
    grams: list[str] = []
    words = t.split(" ")
    for w in words:
        if re.fullmatch(r"[a-z0-9]+", w):
            grams.append(w)
            if len(w) > n:
                grams += [w[i:i + n] for i in range(len(w) - n + 1)]
        else:
            # 中文连续段
            for i in range(len(w) - n + 1):
                grams.append(w[i:i + n])
    return grams or [t]


class BaseEmbedder:
    name = "base"

    def embed(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError


class LocalHashEmbedder(BaseEmbedder):
    """哈希向量：同 n-gram -> 同桶，桶计数 -> L2 归一化。"""
    name = "local-hash"

    def __init__(self, dim: int = 512):
        self.dim = dim

    def _bucket(self, gram: str) -> int:
        h = hashlib.md5(gram.encode("utf-8")).digest()
        return int.from_bytes(h[:4], "big") % self.dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            vec = [0.0] * self.dim
            for g in _ngrams(text):
                vec[self._bucket(g)] += 1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            out.append([round(v / norm, 6) for v in vec])
        return out

    def embed_query(self, text: str) -> list[float]:
        return self.embed([text])[0]


class LCEmbedder(BaseEmbedder):
    """OpenAI 兼容 embedding（embedding_provider=openai 时用）。"""
    name = "openai"

    def __init__(self):
        from langchain_openai import OpenAIEmbeddings
        conf = settings.provider_conf()
        # U20/L3：必须显式传 base_url——否则任何 OpenAI 兼容厂家（阿里/火山等）
        # 都会被打到 OpenAI 官方域名导致 401/404。优先级：显式配置
        # EMBEDDING_BASE_URL > 当前 LLM 厂家的 base_url
        base_url = getattr(settings, "embedding_base_url", None) or conf["base_url"]
        self._inner = OpenAIEmbeddings(
            model=settings.embedding_model,
            api_key=conf["api_key"],
            base_url=base_url,
        )

    def embed(self, texts: list[str]) -> list[list[float]]:
        return self._inner.embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._inner.embed_query(text)


# ------------------------------------------------------------------ 工厂
_embedder: BaseEmbedder | None = None


def get_embedder() -> BaseEmbedder:
    """按配置返回 embedding 实例（本地默认，远程可选，失败回退本地）。"""
    global _embedder
    if _embedder is not None:
        return _embedder
    if (settings.embedding_provider or "local").lower() == "openai":
        try:
            _embedder = LCEmbedder()
            return _embedder
        except Exception:                  # noqa: BLE001 —— 远程不可用不致命
            from core.logging import get_logger
            get_logger(__name__).warning("远程 embedding 不可用，回退本地哈希向量")
    _embedder = LocalHashEmbedder(dim=settings.embedding_dim)
    return _embedder


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def reset_embedder() -> None:
    """测试用：重置单例。"""
    global _embedder
    _embedder = None
