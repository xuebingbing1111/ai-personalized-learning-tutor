"""短期记忆：会话内的最近对话窗口（EDU-FR-014）。

实现就是"取最近 N 条消息拼成文本"，交给 chat 提示词的 history_block。
"""
from __future__ import annotations

from db.orm import SessionLocal
from db.repositories import ConversationRepo, MessageRepo


def build_history_block(session_id: str, student_id: str,
                        limit: int | None = None) -> str:
    """最近对话文本（越权返回空串 —— 和 404 语义分开处理）。"""
    with SessionLocal() as db:
        if ConversationRepo.get(db, session_id, student_id) is None:
            return ""
        rows = MessageRepo.history(db, session_id, limit=limit)
    if not rows:
        return "（还没有历史对话）"
    lines = []
    for m in rows:
        who = "学生" if m.role == "user" else "导师"
        lines.append(f"{who}：{m.content}")
    return "\n".join(lines)
