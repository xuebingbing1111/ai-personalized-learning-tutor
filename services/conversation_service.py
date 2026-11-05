"""会话创建 / 读取 / 归档（EDU-FR-036 + 隔离 EDU-FR-018）。"""
from __future__ import annotations

from db.orm import SessionLocal
from db.repositories import ConversationRepo, MessageRepo
from services.permission import require_session_owner


def create_conversation(student_id: str, title: str | None = None) -> dict:
    with SessionLocal() as db:
        c = ConversationRepo.create(db, student_id, title)
        return {"session_id": c.session_id, "title": c.title,
                "status": c.status, "created_at": c.created_at}


def list_conversations(student_id: str, include_archived: bool = False) -> list[dict]:
    with SessionLocal() as db:
        return [{"session_id": c.session_id, "title": c.title, "status": c.status,
                 "created_at": c.created_at}
                for c in ConversationRepo.list_of(db, student_id, include_archived)]


def get_messages(session_id: str, student_id: str) -> list[dict]:
    with SessionLocal() as db:
        require_session_owner(db, session_id, student_id)      # 越权 -> 抛 403/404
        rows = MessageRepo.history(db, session_id)
        return [{"message_id": m.message_id, "role": m.role, "content": m.content,
                 "created_at": m.created_at} for m in rows]


def archive_conversation(session_id: str, student_id: str) -> bool:
    with SessionLocal() as db:
        require_session_owner(db, session_id, student_id)
        return ConversationRepo.set_status(db, session_id, student_id, "archived")
