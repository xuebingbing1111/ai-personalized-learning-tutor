"""SQLAlchemy 2.0 声明式模型；表结构与 SRS 第 6 章 / 附录 C 对应（8 基线 + 3 工程化补充）。

基线 8 表：student / course / learning_plan / learning_task /
          conversation / message / user_memory
补充表：  requirement（FR-003 需求修改落地）/ draft_plan（BR-007 草稿两阶段）/
          memory_event（FR-040 留痕）/ audit_log（NFR-004 审计）/
          model_config（AI 导师自配模型，PLAN_AI导师界面升级 2.1）
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone

from sqlalchemy import (Boolean, Float, ForeignKey, Index, Integer, String,
                        Text, create_engine, event, text)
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
    # R03：课程关联的外部教程链接，TEXT 存 JSON 字符串，
    # 结构：[{"name": "菜鸟 Python3 教程", "url": "https://..."}, ...]
    # 由迁移 004 幂等加列；seed 回填；API 层解析为数组透出（见 course_resource_list）
    resources: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String, default="active")

    # 便捷访问器：把 JSON 字符串当列表用
    @property
    def chapter_list(self) -> list[dict]:
        return json.loads(self.chapters) if self.chapters else []

    @property
    def prerequisite_list(self) -> list[str]:
        return json.loads(self.prerequisites) if self.prerequisites else []

    @property
    def course_resource_list(self) -> list[dict]:
        """解析 resources JSON 为 [{name, url}] 列表；空/坏数据返回 []。

        坏 JSON 容忍为空：教程链接是增强信息，不因数据问题拖垮课程列表接口。
        """
        if not self.resources:
            return []
        try:
            return json.loads(self.resources)
        except (ValueError, TypeError):
            return []


class LearningPlan(Base):
    __tablename__ = "learning_plan"
    plan_id: Mapped[str] = mapped_column(String, primary_key=True,
                                         default=lambda: new_id("plan"))
    student_id: Mapped[str] = mapped_column(ForeignKey("student.student_id"), nullable=False)
    goal: Mapped[str] = mapped_column(Text, nullable=False)
    start_date: Mapped[str] = mapped_column(String, nullable=False)
    end_date: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, default="draft", nullable=False)
    # U12/M4：学生确认的每日学习时长（分钟）。历史数据为 NULL（迁移前旧行
    # 没有该列值），读取路径必须容忍 None；初值来源见 plan_chain.resolve_daily_minutes
    daily_minutes: Mapped[int | None] = mapped_column(Integer)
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
    # U15/M6：任务关联的课程 ID（由模型按课程目录结构化输出，后端校验后采信）。
    # 旧数据为 NULL —— 先修校验对 NULL 走标题 substring 匹配降级（M6 拍板方案）
    course_id: Mapped[str | None] = mapped_column(String)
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
    # U08/M2：唯一键必须含 student_id（否则跨学生误合并），维度为
    # (student_id, memory_type, memory_key)
    __table_args__ = (
        # 取舍说明：采用【部分唯一索引】（仅约束 is_active=1 的活跃记忆），
        # 而非全行唯一约束。原因：软删除/被新版本替代的历史记忆保留 is_active=0，
        # 若全行唯一，同 key 的历史版本会阻止写入新记忆；部分索引让活跃记忆
        # 严格唯一、历史留痕不受影响。代价是迁移/重建索引需带 WHERE 子句
        # （见 scripts/migrate_001_memory_unique.py 与 schema.sql.sql）。
        Index("uq_user_memory_student_type_key",
              "student_id", "memory_type", "memory_key",
              unique=True, sqlite_where=text("is_active = 1")),
    )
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


class ModelConfig(Base):
    """学生自配模型配置（PLAN_AI导师界面升级 2.1，第 12 张表）。

    用途：AI 导师对话链可选用学生自配的 OpenAI 兼容模型；
    需求解析/计划生成链不受影响（系统默认）。

    安全要点：
    - api_key 服务端明文存储于本表（本地部署风险可控），但 API 层【只回显
      脱敏值】（sk-**** + 末 4 位），永不返回完整 key；
    - student_id 归属校验是安全红线：所有查询必须双条件过滤（config_id +
      student_id），越权访问返回 404。
    """
    __tablename__ = "model_config"
    __table_args__ = (
        # is_active 唯一性（每学生最多一条 True）：用 SQLite 部分唯一索引，
        # 仅约束 is_active=1 的行。与 user_memory 的 uq_..._active 同一取舍：
        # 非 active 行（False/0）可以有任意多条，不触发唯一冲突。
        # 「先清后设」的切换事务逻辑放 Repo 层（ModelConfigRepo.set_active），
        # 数据库索引作为并发兜底。
        Index("uq_model_config_active", "student_id", unique=True,
              sqlite_where=text("is_active = 1")),
    )
    config_id: Mapped[str] = mapped_column(String, primary_key=True,
                                           default=lambda: new_id("mcfg"))
    student_id: Mapped[str] = mapped_column(ForeignKey("student.student_id"),
                                            nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)        # 显示名
    model_name: Mapped[str] = mapped_column(String, nullable=False)  # 如 deepseek-chat
    base_url: Mapped[str] = mapped_column(String, nullable=False)    # OpenAI 兼容地址
    api_key: Mapped[str] = mapped_column(String, nullable=False)     # 服务端存储，接口脱敏
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[str] = mapped_column(String, default=now_iso, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, default=now_iso, nullable=False)


class MessageAttachment(Base):
    """消息附件（PLAN_对话能力升级 A01，第 13 张表）。

    生命周期：「先传后绑」——上传时 message_id 为 NULL（附件先落盘落库），
    用户带 attachment_ids 发消息时在同一事务内回填 message_id；
    chat 事务回滚时绑定一并回滚（同一 Session 天然保证）。

    安全要点：
    - student_id 必填且参与一切查询过滤（双条件红线，越权 404）；
    - filename 存原始文件名【仅用于展示】，磁盘路径只用 uuid 命名
      （防路径穿越，见 api/v1/uploads.py）；
    - kind: "image"（走模型视觉能力）/ "document"（服务端解析文本）。
    """
    __tablename__ = "message_attachment"
    attachment_id: Mapped[str] = mapped_column(String, primary_key=True,
                                               default=lambda: new_id("att"))
    student_id: Mapped[str] = mapped_column(ForeignKey("student.student_id"),
                                            nullable=False)
    message_id: Mapped[str | None] = mapped_column(String)   # NULL=未绑定
    filename: Mapped[str] = mapped_column(String, nullable=False)   # 原始文件名（仅展示）
    mime: Mapped[str] = mapped_column(String, nullable=False)
    kind: Mapped[str] = mapped_column(String, nullable=False)       # image / document
    size: Mapped[int] = mapped_column(Integer, nullable=False)      # 字节
    path: Mapped[str] = mapped_column(String, nullable=False)       # 服务端相对路径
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
    """SQLite 默认关闭外键，必须显式打开，否则 REFERENCES 形同虚设。

    U08 补充（并发 upsert 保障）：
    - busy_timeout：并发写锁等待 5s，避免瞬时争用直接报 database is locked；
    - journal_mode=WAL：读写不互斥、写写可在锁等待下串行提交。默认的
      rollback journal 模式下，"先读后写升级锁"的并发组合会直接死锁报错，
      U09 的并发去重测试（8 线程并发 upsert）依赖 WAL 才能稳定通过。
    """
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.execute("PRAGMA journal_mode=WAL")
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
