"""混合记忆检索：关键词 + 语义向量，RRF 融合（EDU-FR-041）。

为什么混合：关键词擅长精确命中（课程名、术语），向量擅长语义近似
（"学不进去" ~ "缺乏动力"）。RRF（Reciprocal Rank Fusion）不需要调分数权重，
只看排名，是教学版最稳的融合法。
"""
from __future__ import annotations

from db.orm import UserMemory
from db.repositories import MemoryRepo
from db.orm import SessionLocal
from memory.vector_store import cosine, get_embedder


def _rrf(ranks: list[list[str]], k: int = 60) -> list[tuple[str, float]]:
    """多路排名 -> 融合排名。ranks = [每一路的 id 排名列表]。"""
    scores: dict[str, float] = {}
    for ranking in ranks:
        for pos, mid in enumerate(ranking):
            scores[mid] = scores.get(mid, 0.0) + 1.0 / (k + pos + 1)
    return sorted(scores.items(), key=lambda x: -x[1])


def hybrid_search(db, student_id: str, query: str, top_k: int = 5,
                  memory_type: str | None = None) -> list[UserMemory]:
    """两路检索 + RRF 融合。必须传 db（调用方负责会话与隔离上下文）。

    参数 memory_type：U22/L7——记忆类型过滤（goal/weakness/preference）。
    隔离说明：过滤在 MemoryRepo.list_of 内【与学生子集过滤叠加】完成
    （SQL 同时带 student_id 与 memory_type 条件），绝不扩大可见范围。
    """
    # ★ 已强制 student 过滤；memory_type 在同一学生子集内叠加过滤
    memories = MemoryRepo.list_of(db, student_id, memory_type)
    if not memories:
        return []

    # 路 1：关键词（简单包含匹配，中文够用）
    q = (query or "").lower()
    kw_rank = [m.memory_id for m in memories
               if q and (q in (m.content or "").lower()
                         or q in (m.memory_key or "").lower())]

    # 路 2：语义（余弦相似度排名）
    emb = get_embedder()
    qvec = emb.embed_query(query or "")
    sem_scored = [(cosine(qvec, m.embedding_list), m.memory_id) for m in memories]
    sem_rank = [mid for score, mid in sorted(sem_scored, reverse=True) if score > 0.01]

    # 融合 + 按融合分数取回对象
    fused = _rrf([kw_rank, sem_rank])[:top_k]
    by_id = {m.memory_id: m for m in memories}
    return [by_id[mid] for mid, _ in fused if mid in by_id]


def search_for_api(student_id: str, query: str, top_k: int = 5,
                   memory_type: str | None = None) -> list[dict]:
    """接口层直接可用的版本（自己开会话）。

    参数 memory_type：U22/L7——按记忆类型过滤检索结果（可空）。
    """
    with SessionLocal() as db:
        rows = hybrid_search(db, student_id, query, top_k,
                             memory_type=memory_type)
    return [{"memory_id": m.memory_id, "memory_type": m.memory_type,
             "memory_key": m.memory_key, "content": m.content,
             "confidence": m.confidence} for m in rows]


def build_context_block(db, student_id: str, query: str, top_k: int = 5) -> str:
    """给 chat 提示词的记忆块文本。"""
    rows = hybrid_search(db, student_id, query, top_k)
    if not rows:
        return "（暂无相关长期记忆）"
    lines = []
    for m in rows:
        lines.append(f"- [{m.memory_type}] {m.memory_key}：{m.content}")
    return "\n".join(lines)
