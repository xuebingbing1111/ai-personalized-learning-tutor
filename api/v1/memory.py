"""长期记忆接口：查看 / 手动增改 / 删除 / 检索 / 留痕（EDU-FR-019~024 + FR-041）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from api.envelope import ok, page
from core.deps import get_current_student
from core.errors import NotFoundError
from db.orm import Student, get_db
from db.repositories import MemoryRepo
from memory.retriever import search_for_api
from memory.vector_store import get_embedder
from models.api import MemoryIn, MemorySearchIn
from models.enums import MemoryType

router = APIRouter(prefix="/api/v1/memory", tags=["memory"])


@router.get("")
def list_all(memory_type: MemoryType | None = None,
             student: Student = Depends(get_current_student),
             db: Session = Depends(get_db)) -> dict:
    """FR-019/020：查看学生的长期记忆（含置信度）。"""
    rows = MemoryRepo.list_of(db, student.student_id,
                              memory_type.value if memory_type else None)
    return page([{
        "memory_id": m.memory_id, "memory_type": m.memory_type,
        "memory_key": m.memory_key, "content": m.content,
        "confidence": m.confidence, "updated_at": m.updated_at,
    } for m in rows])


@router.post("")
def upsert(body: MemoryIn,
           student: Student = Depends(get_current_student),
           db: Session = Depends(get_db)) -> dict:
    """FR-023：学生手动增改自己的记忆。"""
    from memory.long_term import _memory_text
    emb = get_embedder().embed_query(_memory_text(body.memory_key, body.content))
    mem, action = MemoryRepo.upsert(
        db, student_id=student.student_id,
        memory_type=body.memory_type.value, memory_key=body.memory_key,
        content=body.content, embedding=emb,
        confidence=body.confidence)
    MemoryRepo.log_event(db, memory_id=mem.memory_id,
                         student_id=student.student_id, action=action,
                         new_content=body.content, reason="manual")
    return ok({"memory_id": mem.memory_id, "action": action},
              message="记忆已保存" if action == "create" else "记忆已更新")


@router.post("/search")
def search(body: MemorySearchIn,
           student: Student = Depends(get_current_student)) -> dict:
    """FR-041：关键词 + 语义混合检索（RRF 融合）。

    U22/L7：body.memory_type 落实——为空检索全部类型；非空则在学生子集内
    按类型过滤（过滤逻辑在 MemoryRepo.list_of，与学生隔离条件叠加，见
    memory/retriever.hybrid_search）。
    """
    rows = search_for_api(student.student_id, body.query,
                          top_k=body.top_k,
                          memory_type=body.memory_type.value if body.memory_type else None)
    return page(rows)


@router.delete("/{memory_id}")
def delete(memory_id: str,
           student: Student = Depends(get_current_student),
           db: Session = Depends(get_db)) -> dict:
    """FR-024：删除（软删除，历史留痕不抹掉）。"""
    if not MemoryRepo.soft_delete(db, memory_id, student.student_id):
        raise NotFoundError("记忆不存在或无权访问")
    return ok(message="记忆已删除（软删除，事件记录保留）")


@router.get("/{memory_id}/events")
def events(memory_id: str,
           student: Student = Depends(get_current_student),
           db: Session = Depends(get_db)) -> dict:
    """FR-040：记忆变更留痕（审计用）。"""
    rows = MemoryRepo.events(db, memory_id, student.student_id)
    if not rows:
        raise NotFoundError("记忆不存在或无权访问")
    return page([{"event_id": e.event_id, "action": e.action,
                  "old_content": e.old_content, "new_content": e.new_content,
                  "reason": e.reason, "created_at": e.created_at}
                 for e in rows])
