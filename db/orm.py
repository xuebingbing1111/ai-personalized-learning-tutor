"""SQLAlchemy 2.0 声明式模型；表结构与 SRS 第 6 章 / 附录 C 对应（8 基线 + 3 工程化补充）。

基线 8 表：student / course / learning_plan / learning_task /
          conversation / message / user_memory
补充表：  requirement（FR-003 需求修改落地）/ draft_plan（BR-007 草稿两阶段）/
          memory_event（FR-040 留痕）/ audit_log（NFR-004 审计）
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone

from sqlalchemy import (Boolean, Float, ForeignKey, Integer, String, Text,
                        create_engine, event)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import (DeclarativeBase, Mapped, Session, mapped_column,
                            relationship, sessionmaker)

from core.config import settings


def now_iso() -> str:
    # microseconds：同一秒内连续写入的多条消息也能按时间正确排序
    # （seconds 精度下 chat 的 user/assistant 消息会同秒，排序退化成按
    # 随机 uuid —— AT-005 曾因此挂掉）
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="microseconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


class Base(DeclarativeBase):
    pass


# ---------------------------------------------------------------- 基线表
class Student(Base):
    __tablename__ = "student"
    student_id: Mapped[str] = mapped_column(String, primary_key=True,
                                            default=lambda: new_id("stu"))
    name: Mapped[str] = mapped_column(String, nullable=False)
    level: Mapped[str | None] = mapped_column(String)
    role: Mapped[str] = mapped_column(String, default="student", nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String, default=now_iso, nullable=False)


class Course(Base):
    __tablename__ = "course"
    course_id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    category: Mapped[str | None] = mapped_column(String)
    chapters: Mapped[str | None] = mapped_column(Text)          # JSON
    prerequisites: Mapped[str | None] = mapped_column(Text)     # JSON
    total_minutes: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String, default="active")

    # 便捷访问器：把 JSON 字符串当列表用
    @property
    def chapter_list(self) -> list[dict]:
        return json.loads(self.chapters) if self.chapters else []

    @property
    def prerequisite_list(self) -> list[str]:
        return json.loads(self.prerequisites) if self.prerequisites else []


class LearningPlan(Base):
    __tablename__ = "learning_plan"
    plan_id: Mapped[str] = mapped_column(String, primary_key=True,
                                         default=lambda: new_id("plan"))
    student_id: Mapped[str] = mapped_column(ForeignKey("student.student_id"), nullable=False)
    goal: Mapped[str] = mapped_column(Text, nullable=False)
    start_date: Mapped[str] = mapped_column(String, nullable=False)
    end_date: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, default="draft", nullable=False)
    created_at: Mapped[str] = mapped_column(String, default=now_iso, nullable=False)

    tasks: Mapped[list["LearningTask"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan")


class LearningTask(Base):
    __tablename__ = "learning_task"
    task_id: Mapped[str] = mapped_column(String, primary_key=True,
                                         default=lambda: new_id("task"))
    plan_id: Mapped[str] = mapped_column(ForeignKey("learning_plan.plan_id"), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    planned_minutes: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String, default="not_started", nullable=False)
    due_date: Mapped[str | None] = mapped_column(String)
    stage: Mapped[str | None] = mapped_column(String)
    original_status: Mapped[str | None] = mapped_column(String)   # FR-016 延期留原始状态
    completed_at: Mapped[str | None] = mapped_column(String)

    plan: Mapped[LearningPlan] = relationship(back_populates="tasks")


class Conversation(Base):
    __tablename__ = "conversation"
    session_id: Mapped[str] = mapped_column(String, primary_key=True,
                                            default=lambda: new_id("sess"))
    student_id: Mapped[str] = mapped_column(ForeignKey("student.student_id"), nullable=False)
    title: Mapped[str | None] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default="active", nullable=False)
    created_at: Mapped[str] = mapped_column(String, default=now_iso, nullable=False)

    messages: Mapped[list["Message"]] = relationship(
        back_populates="session", cascade="all, delete-orphan")


class Message(Base):
    __tablename__ = "message"
    message_id: Mapped[str] = mapped_column(String, primary_key=True,
                                            default=lambda: new_id("msg"))
    session_id: Mapped[str] = mapped_column(ForeignKey("conversation.session_id"), nullable=False)
    role: Mapped[str] = mapped_column(String, nullable=False)   # user / assistant / system
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String, default=now_iso, nullable=False)

    session: Mapped[Conversation] = relationship(back_populates="messages")


class UserMemory(Base):
    __tablename__ = "user_memory"
    memory_id: Mapped[str] = mapped_column(String, primary_key=True,
                                           default=lambda: new_id("mem"))
    student_id: Mapped[str] = mapped_column(ForeignKey("student.student_id"), nullable=False)
    memory_type: Mapped[str] = mapped_column(String, nullable=False)  # goal/weakness/preference
    memory_key: Mapped[str] = mapped_column(String, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[str | None] = mapped_column(Text)          # JSON 向量数组
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, default=now_iso, nullable=False)
    created_at: Mapped[str] = mapped_column(String, default=now_iso, nullable=False)

    @property
    def vector(self) -> list[float] | None:
        return json.loads(self.embedding) if self.embedding else None

    @property
    def embedding_list(self) -> list[float]:
        """retriever 使用的安全版：空向量 -> []。"""
        return json.loads(self.embedding) if self.embedding else []


# ---------------------------------------------------------------- 补充表
class Requirement(Base):
    __tablename__ = "requirement"
    requirement_id: Mapped[str] = mapped_column(String, primary_key=True,
                                                default=lambda: new_id("req"))
    student_id: Mapped[str] = mapped_column(ForeignKey("student.student_id"), nullable=False)
    learning_goal: Mapped[str] = mapped_column(Text, nullable=False)
    current_level: Mapped[str] = mapped_column(Text, nullable=False)
    target_date: Mapped[str] = mapped_column(String, nullable=False)
    daily_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    weak_topics: Mapped[str | None] = mapped_column(Text)        # JSON 数组
    status: Mapped[str] = mapped_column(String, default="active", nullable=False)
    raw_input: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, default=now_iso, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, default=now_iso, nullable=False)

    @property
    def weak_topics_list(self) -> list[str]:
        return json.loads(self.weak_topics) if self.weak_topics else []


class DraftPlan(Base):
    __tablename__ = "draft_plan"
    draft_id: Mapped[str] = mapped_column(String, primary_key=True,
                                          default=lambda: new_id("draft"))
    student_id: Mapped[str] = mapped_column(ForeignKey("student.student_id"), nullable=False)
    requirement_id: Mapped[str | None] = mapped_column(String)
    payload: Mapped[str] = mapped_column(Text, nullable=False)   # 计划 JSON
    warnings: Mapped[str | None] = mapped_column(Text)           # JSON 数组
    created_at: Mapped[str] = mapped_column(String, default=now_iso, nullable=False)


class MemoryEvent(Base):
    __tablename__ = "memory_event"
    event_id: Mapped[str] = mapped_column(String, primary_key=True,
                                          default=lambda: new_id("mevt"))
    memory_id: Mapped[str] = mapped_column(String, nullable=False)
    student_id: Mapped[str] = mapped_column(String, nullable=False)
    action: Mapped[str] = mapped_column(String, nullable=False)  # create/update/keep/ignore/delete
    old_content: Mapped[str | None] = mapped_column(Text)
    new_content: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, default=now_iso, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_log"
    log_id: Mapped[str] = mapped_column(String, primary_key=True,
                                        default=lambda: new_id("log"))
    student_id: Mapped[str | None] = mapped_column(String)
    actor: Mapped[str | None] = mapped_column(String)            # student/teacher/system/llm
    action: Mapped[str] = mapped_column(String, nullable=False)
    target: Mapped[str | None] = mapped_column(String)
    detail: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, default=now_iso, nullable=False)


# ---------------------------------------------------------------- 引擎与会话
engine: Engine = create_engine(
    settings.db_url,
    echo=False,
    future=True,
    connect_args={"check_same_thread": False},   # FastAPI 多线程必需
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, _):
    """SQLite 默认关闭外键，必须显式打开，否则 REFERENCES 形同虚设。"""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    """FastAPI 依赖：每个请求一个会话，请求结束自动关闭。"""
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """建表（开发期用；生产建议用 Alembic 迁移）。"""
    os.makedirs(os.path.dirname(str(settings.db_file)) or ".", exist_ok=True)
    Base.metadata.create_all(bind=engine)
