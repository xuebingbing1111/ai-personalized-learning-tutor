"""会话与辅导对话接口（EDU-FR-036 + FR-014/026）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from api.envelope import ok, page
from chains.chat_chain import chat_with_memory
from core.deps import get_current_student
from core.errors import NotFoundError
from db.orm import SessionLocal, Student, get_db
from db.repositories import AuditRepo, ConversationRepo, MessageRepo
from memory.retriever import hybrid_search
from models.api import ChatIn, ChatOut, CreateConversationIn

router = APIRouter(prefix="/api/v1/conversations", tags=["conversations"])


@router.post("")
def create(body: CreateConversationIn | None = None,
           student: Student = Depends(get_current_student),
           db: Session = Depends(get_db)) -> dict:
    c = ConversationRepo.create(db, student.student_id,
                                body.title if body else None)
    return ok({"session_id": c.session_id, "title": c.title,
               "status": c.status, "created_at": c.created_at},
              message="会话已创建")


@router.get("")
def list_all(include_archived: bool = False,
             student: Student = Depends(get_current_student),
             db: Session = Depends(get_db)) -> dict:
    rows = ConversationRepo.list_of(db, student.student_id, include_archived)
    return page([{"session_id": c.session_id, "title": c.title,
                  "status": c.status, "created_at": c.created_at}
                 for c in rows])


@router.get("/{session_id}/messages")
def messages(session_id: str,
             student: Student = Depends(get_current_student),
             db: Session = Depends(get_db)) -> dict:
    if ConversationRepo.get(db, session_id, student.student_id) is None:
        raise NotFoundError("会话不存在或无权访问")
    rows = MessageRepo.history(db, session_id)
    return page([{"message_id": m.message_id, "role": m.role,
                  "content": m.content, "created_at": m.created_at}
                 for m in rows])


@router.post("/{session_id}/chat")
def chat(session_id: str, body: ChatIn,
         student: Student = Depends(get_current_student),
         db: Session = Depends(get_db)) -> dict:
    """核心接口：一轮辅导对话（工具调用 + 记忆检索 + 记忆写入）。"""
    if ConversationRepo.get(db, session_id, student.student_id) is None:
        raise NotFoundError("会话不存在或无权访问")
    MessageRepo.add(db, session_id, "user", body.message)

    import time
    t0 = time.perf_counter()
    result = chat_with_memory(student.student_id, session_id, body.message)
    elapsed = int((time.perf_counter() - t0) * 1000)

    MessageRepo.add(db, session_id, "assistant", result["answer"])
    AuditRepo.log(db, action="chat", student_id=student.student_id,
                  target=session_id,
                  detail=f"tools={len(result.get('tool_calls', []))}")

    out = ChatOut(session_id=session_id, answer=result["answer"],
                  used_memories=result.get("used_memories", []),
                  tool_calls=result.get("tool_calls", []),
                  elapsed_ms=elapsed)
    return ok(out.model_dump(), message="ok")


@router.delete("/{session_id}")
def archive(session_id: str,
            student: Student = Depends(get_current_student),
            db: Session = Depends(get_db)) -> dict:
    if not ConversationRepo.set_status(db, session_id, student.student_id,
                                       "archived"):
        raise NotFoundError("会话不存在或无权访问")
    return ok(message="会话已归档")
