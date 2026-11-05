"""长期记忆写入编排：抽取 -> 冲突消解 -> 落库 -> 留痕（EDU-FR-019~023 + BR-013）。

4 个触发点（调用方在各事件发生时调用 remember_on_event）：
  requirement_saved  需求保存（学生自述是最高质量的画像来源）
  plan_confirmed     计划确认（目标稳定下来）
  task_done          任务完成（推断出偏好/弱点，如"完成得快说明偏简单"）
  chat_turn          普通对话轮（低频抽取，失败静默）
"""
from __future__ import annotations

from core.logging import get_logger
from db.orm import SessionLocal
from db.repositories import MemoryRepo
from memory.conflict import should_extract
from memory.extractor import extract_candidates
from memory.vector_store import get_embedder

logger = get_logger(__name__)


def _memory_text(memory_key: str, content: str) -> str:
    """参与向量化的文本 = key + content。

    key 是人工/模型归纳的主题词（如"薄弱点"），学生提问里的词往往更接近
    key 而不是 content 的表述 —— 一起进向量，检索召回更稳。
    """
    return f"{memory_key}：{content}"


def remember_on_event(student_id: str, text: str, source: str) -> list[dict]:
    """事件触发记忆写入。返回写入/更新明细（给接口层返回给前端展示）。"""
    if not should_extract(source):
        return []                         # BR-013：白名单之外的来源不写记忆
    candidates = extract_candidates(text)
    if not candidates:
        return []

    emb = get_embedder()
    results = []
    # 同一批候选里先按 key 去重（后者覆盖前者）
    deduped = {c.memory_type + "|" + c.memory_key: c for c in candidates}
    with SessionLocal() as db:
        for c in deduped.values():
            # 冲突消解：看库里有没有同 type+key 的活跃记忆
            existing = MemoryRepo.list_of(db, student_id, c.memory_type)
            old = next((m for m in existing
                        if m.memory_key == c.memory_key), None)

            if old is not None:
                from memory.conflict import reconcile
                decision = reconcile(old.content, c.content,
                                     c.memory_type, c.memory_key)
                if decision.action == "keep":
                    MemoryRepo.log_event(db, memory_id=old.memory_id,
                                         student_id=student_id, action="keep",
                                         old_content=old.content,
                                         new_content=c.content,
                                         reason=decision.reason)
                    continue
                if decision.action == "ignore":
                    MemoryRepo.log_event(db, memory_id=old.memory_id,
                                         student_id=student_id, action="ignore",
                                         old_content=old.content,
                                         new_content=c.content,
                                         reason=decision.reason)
                    continue
                # action 为 update，或 create 但旧记忆已存在（罕见）-> 都按更新处理，
                # 必须留痕 old_content（EDU-FR-040：旧内容不丢失）
                if decision.action == "update":
                    content = decision.merged_content or c.content
                    reason = decision.reason
                else:
                    content = decision.merged_content or c.content
                    reason = decision.reason or "旧记忆存在，按更新处理"
                old_snapshot = old.content     # upsert 会原地改 old，先留快照
                vector = emb.embed_query(_memory_text(c.memory_key, content))
                _, action = MemoryRepo.upsert(
                    db, student_id=student_id, memory_type=c.memory_type,
                    memory_key=c.memory_key, content=content,
                    embedding=vector, confidence=c.confidence)
                MemoryRepo.log_event(db, memory_id=old.memory_id,
                                     student_id=student_id, action="update",
                                     old_content=old_snapshot,
                                     new_content=content,
                                     reason=reason)
                results.append({"action": "update", "key": c.memory_key,
                                "content": content, "reason": reason})
                continue
            else:
                content = c.content

            vector = emb.embed_query(_memory_text(c.memory_key, content))
            mem, action = MemoryRepo.upsert(
                db, student_id=student_id, memory_type=c.memory_type,
                memory_key=c.memory_key, content=content,
                embedding=vector, confidence=c.confidence)
            MemoryRepo.log_event(db, memory_id=mem.memory_id,
                                 student_id=student_id, action=action,
                                 new_content=content, reason=f"source={source}")
            results.append({"action": action, "key": c.memory_key,
                            "content": content, "reason": f"source={source}"})
    if results:
        logger.info("记忆写入 %d 条（student=%s source=%s）",
                    len(results), student_id, source)
    return results
