"""仓储层：数据访问的唯一入口。

★ 铁律（EDU-BR-005 / EDU-BR-012 / EDU-FR-018）：
   凡是学生私有数据，student_id 必须是必填参数，并在 SQL 里参与过滤。
   禁止提供"不带 student_id 的按主键查询"这类危险方法。
"""
from __future__ import annotations

import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from db.orm import (AuditLog, Conversation, Course, DraftPlan, LearningPlan,
                    LearningTask, MemoryEvent, Message, Requirement, Student,
                    UserMemory, new_id, now_iso)


# ------------------------------------------------------------------ 学生
class StudentRepo:
    @staticmethod
    def create(db: Session, name: str, level: str = "零基础",
               role: str = "student", password_hash: str | None = None) -> Student:
        stu = Student(student_id=new_id("stu"), name=name, level=level,
                      role=role, password_hash=password_hash)
        db.add(stu)
        db.commit()
        return stu

    @staticmethod
    def get_by_id(db: Session, student_id: str) -> Student | None:
        return db.get(Student, student_id)

    @staticmethod
    def get_by_name(db: Session, name: str) -> Student | None:
        return db.scalar(select(Student).where(Student.name == name))

    @staticmethod
    def update(db: Session, student_id: str, **fields) -> Student | None:
        stu = db.get(Student, student_id)
        if not stu:
            return None
        for k, v in fields.items():
            if hasattr(stu, k) and v is not None:
                setattr(stu, k, v)
        db.commit()
        return stu


# ------------------------------------------------------------------ 课程
class CourseRepo:
    @staticmethod
    def search(db: Session, keyword: str | None = None,
               category: str | None = None, limit: int = 20) -> list[Course]:
        stmt = select(Course).where(Course.status == "active")
        if keyword:
            like = f"%{keyword}%"
            stmt = stmt.where(Course.name.like(like) | Course.category.like(like))
        if category:
            stmt = stmt.where(Course.category == category)
        return list(db.scalars(stmt.limit(limit)))

    @staticmethod
    def get(db: Session, course_id: str) -> Course | None:
        return db.get(Course, course_id)

    @staticmethod
    def all_active(db: Session) -> list[Course]:
        return list(db.scalars(select(Course).where(Course.status == "active")))


# ------------------------------------------------------------------ 需求
class RequirementRepo:
    @staticmethod
    def create(db: Session, *, student_id: str, learning_goal: str, current_level: str,
               target_date: str, daily_minutes: int, weak_topics: list[str] | None = None,
               raw_input: str | None = None) -> Requirement:
        req = Requirement(
            student_id=student_id, learning_goal=learning_goal,
            current_level=current_level, target_date=target_date,
            daily_minutes=daily_minutes,
            weak_topics=json.dumps(weak_topics or [], ensure_ascii=False),
            raw_input=raw_input,
        )
        db.add(req)
        db.commit()
        return req

    @staticmethod
    def get(db: Session, requirement_id: str, student_id: str) -> Requirement | None:
        """带 student_id 的查询：越权访问自然返回 None（EDU-BR-005）。"""
        return db.scalar(select(Requirement).where(
            Requirement.requirement_id == requirement_id,
            Requirement.student_id == student_id))

    @staticmethod
    def current(db: Session, student_id: str) -> Requirement | None:
        return db.scalar(select(Requirement).where(
            Requirement.student_id == student_id,
            Requirement.status == "active").order_by(Requirement.created_at.desc()))

    @staticmethod
    def update(db: Session, requirement_id: str, student_id: str,
               **fields) -> Requirement | None:
        req = RequirementRepo.get(db, requirement_id, student_id)
        if not req:
            return None
        for k, v in fields.items():
            if hasattr(req, k) and v is not None:
                setattr(req, k, v)
        req.updated_at = now_iso()
        db.commit()
        return req

    @staticmethod
    def supersede(db: Session, student_id: str, keep_id: str | None = None) -> None:
        """把该学生其它有效需求标记为 superseded（保证唯一有效需求）。"""
        stmt = select(Requirement).where(
            Requirement.student_id == student_id,
            Requirement.status == "active")
        for r in db.scalars(stmt):
            if r.requirement_id != keep_id:
                r.status = "superseded"
                r.updated_at = now_iso()
        db.commit()


# ------------------------------------------------------------------ 计划
class PlanRepo:
    @staticmethod
    def save_draft(db: Session, *, student_id: str, payload: dict,
                   requirement_id: str | None = None,
                   warnings: list[str] | None = None) -> DraftPlan:
        d = DraftPlan(student_id=student_id, requirement_id=requirement_id,
                      payload=json.dumps(payload, ensure_ascii=False),
                      warnings=json.dumps(warnings or [], ensure_ascii=False))
        db.add(d)
        db.commit()
        return d

    @staticmethod
    def get_draft(db: Session, draft_id: str, student_id: str) -> DraftPlan | None:
        return db.scalar(select(DraftPlan).where(
            DraftPlan.draft_id == draft_id,
            DraftPlan.student_id == student_id))

    @staticmethod
    def create(db: Session, *, student_id: str, goal: str, start_date: str,
               end_date: str, status: str = "formal") -> LearningPlan:
        p = LearningPlan(student_id=student_id, goal=goal, start_date=start_date,
                         end_date=end_date, status=status)
        db.add(p)
        db.commit()
        return p

    @staticmethod
    def get(db: Session, plan_id: str, student_id: str) -> LearningPlan | None:
        return db.scalar(select(LearningPlan).where(
            LearningPlan.plan_id == plan_id,
            LearningPlan.student_id == student_id))

    @staticmethod
    def current(db: Session, student_id: str) -> LearningPlan | None:
        return db.scalar(select(LearningPlan).where(
            LearningPlan.student_id == student_id,
            LearningPlan.status == "formal").order_by(LearningPlan.created_at.desc()))

    @staticmethod
    def list_of(db: Session, student_id: str) -> list[LearningPlan]:
        return list(db.scalars(select(LearningPlan).where(
            LearningPlan.student_id == student_id).order_by(LearningPlan.created_at.desc())))

    @staticmethod
    def set_status(db: Session, plan_id: str, student_id: str, status: str) -> bool:
        p = PlanRepo.get(db, plan_id, student_id)
        if not p:
            return False
        p.status = status
        db.commit()
        return True


# ------------------------------------------------------------------ 任务
class TaskRepo:
    @staticmethod
    def bulk_create(db: Session, plan_id: str, tasks: list[dict]) -> list[LearningTask]:
        objs = []
        for t in tasks:
            objs.append(LearningTask(
                plan_id=plan_id,
                title=t["title"],
                planned_minutes=t.get("planned_minutes"),
                due_date=t.get("due_date"),
                stage=t.get("stage"),
                status=t.get("status", "not_started"),
            ))
        db.add_all(objs)
        db.commit()
        return objs

    @staticmethod
    def _scoped(student_id: str):
        """任务表没有 student_id，必须通过 plan 关联过滤 —— 越权最容易被漏掉的地方。"""
        return select(LearningTask).join(
            LearningPlan, LearningTask.plan_id == LearningPlan.plan_id
        ).where(LearningPlan.student_id == student_id)

    @staticmethod
    def get(db: Session, task_id: str, student_id: str) -> LearningTask | None:
        return db.scalar(TaskRepo._scoped(student_id).where(LearningTask.task_id == task_id))

    @staticmethod
    def query(db: Session, student_id: str, *, day: str | None = None,
              stage: str | None = None, status: str | None = None,
              plan_id: str | None = None) -> list[LearningTask]:
        stmt = TaskRepo._scoped(student_id)
        if plan_id:
            stmt = stmt.where(LearningTask.plan_id == plan_id)
        if day:
            stmt = stmt.where(LearningTask.due_date == day)
        if stage:
            stmt = stmt.where(LearningTask.stage == stage)
        if status:
            stmt = stmt.where(LearningTask.status == status)
        return list(db.scalars(stmt.order_by(LearningTask.due_date)))

    @staticmethod
    def update_status(db: Session, task_id: str, student_id: str,
                      new_status: str) -> LearningTask | None:
        t = TaskRepo.get(db, task_id, student_id)
        if not t:
            return None
        if new_status == "deferred":
            t.original_status = t.status       # FR-016 保留原始状态
        t.status = new_status
        t.completed_at = now_iso() if new_status == "done" else None
        db.commit()
        return t

    @staticmethod
    def counts(db: Session, student_id: str, plan_id: str | None = None) -> dict:
        """按状态统计（EDU-FR-015 / BR-004：完成率由程序算，不由模型估）。"""
        stmt = TaskRepo._scoped(student_id).with_only_columns(
            LearningTask.status, func.count()
        )
        if plan_id:
            stmt = stmt.where(LearningTask.plan_id == plan_id)
        rows = db.execute(stmt.group_by(LearningTask.status)).all()
        return {status: cnt for status, cnt in rows}


# ------------------------------------------------------------------ 会话与消息
class ConversationRepo:
    @staticmethod
    def create(db: Session, student_id: str, title: str | None = None) -> Conversation:
        c = Conversation(student_id=student_id, title=title)
        db.add(c)
        db.commit()
        return c

    @staticmethod
    def get(db: Session, session_id: str, student_id: str) -> Conversation | None:
        return db.scalar(select(Conversation).where(
            Conversation.session_id == session_id,
            Conversation.student_id == student_id))

    @staticmethod
    def list_of(db: Session, student_id: str, include_archived: bool = False):
        stmt = select(Conversation).where(Conversation.student_id == student_id)
        if not include_archived:
            stmt = stmt.where(Conversation.status == "active")
        return list(db.scalars(stmt.order_by(Conversation.created_at.desc())))

    @staticmethod
    def set_status(db: Session, session_id: str, student_id: str, status: str) -> bool:
        c = ConversationRepo.get(db, session_id, student_id)
        if not c:
            return False
        c.status = status
        db.commit()
        return True


class MessageRepo:
    @staticmethod
    def add(db: Session, session_id: str, role: str, content: str) -> Message:
        m = Message(session_id=session_id, role=role, content=content)
        db.add(m)
        db.commit()
        return m

    @staticmethod
    def history(db: Session, session_id: str, limit: int | None = None) -> list[Message]:
        stmt = select(Message).where(Message.session_id == session_id) \
                             .order_by(Message.created_at.asc(), Message.message_id.asc())
        rows = list(db.scalars(stmt))
        return rows[-limit:] if limit else rows


# ------------------------------------------------------------------ 长期记忆
class MemoryRepo:
    @staticmethod
    def upsert(db: Session, *, student_id: str, memory_type: str, memory_key: str,
               content: str, embedding: list[float] | None = None,
               confidence: float = 1.0) -> tuple[UserMemory, str]:
        """按 (student_id, memory_type, memory_key) 去重写入；返回 (对象, 动作)。"""
        existing = db.scalar(select(UserMemory).where(
            UserMemory.student_id == student_id,
            UserMemory.memory_type == memory_type,
            UserMemory.memory_key == memory_key,
            UserMemory.is_active.is_(True)))

        emb_json = json.dumps(embedding) if embedding else None
        if existing is None:
            mem = UserMemory(student_id=student_id, memory_type=memory_type,
                             memory_key=memory_key, content=content,
                             embedding=emb_json, confidence=confidence)
            db.add(mem)
            db.commit()
            return mem, "create"

        old_content = existing.content
        existing.content = content
        existing.confidence = confidence
        if emb_json:
            existing.embedding = emb_json
        existing.updated_at = now_iso()
        db.commit()
        return existing, "update"

    @staticmethod
    def list_of(db: Session, student_id: str,
                memory_type: str | None = None) -> list[UserMemory]:
        stmt = select(UserMemory).where(
            UserMemory.student_id == student_id,          # ★ BR-012 强制隔离
            UserMemory.is_active.is_(True))
        if memory_type:
            stmt = stmt.where(UserMemory.memory_type == memory_type)
        return list(db.scalars(stmt.order_by(UserMemory.updated_at.desc())))

    @staticmethod
    def get(db: Session, memory_id: str, student_id: str) -> UserMemory | None:
        return db.scalar(select(UserMemory).where(
            UserMemory.memory_id == memory_id,
            UserMemory.student_id == student_id))

    @staticmethod
    def soft_delete(db: Session, memory_id: str, student_id: str) -> bool:
        m = MemoryRepo.get(db, memory_id, student_id)
        if not m:
            return False
        m.is_active = False
        db.commit()
        return True

    @staticmethod
    def log_event(db: Session, *, memory_id: str, student_id: str, action: str,
                  old_content: str | None = None, new_content: str | None = None,
                  reason: str | None = None) -> MemoryEvent:
        e = MemoryEvent(memory_id=memory_id, student_id=student_id, action=action,
                        old_content=old_content, new_content=new_content, reason=reason)
        db.add(e)
        db.commit()
        return e

    @staticmethod
    def events(db: Session, memory_id: str, student_id: str) -> list[MemoryEvent]:
        return list(db.scalars(select(MemoryEvent).where(
            MemoryEvent.memory_id == memory_id,
            MemoryEvent.student_id == student_id).order_by(MemoryEvent.created_at)))


# ------------------------------------------------------------------ 审计
class AuditRepo:
    @staticmethod
    def log(db: Session, *, action: str, student_id: str | None = None,
            actor: str = "system", target: str | None = None,
            detail: str | None = None) -> AuditLog:
        a = AuditLog(student_id=student_id, actor=actor, action=action,
                     target=target, detail=detail)
        db.add(a)
        db.commit()
        return a

    @staticmethod
    def list_of(db: Session, student_id: str | None = None, limit: int = 100):
        stmt = select(AuditLog)
        if student_id:
            stmt = stmt.where(AuditLog.student_id == student_id)
        return list(db.scalars(stmt.order_by(AuditLog.created_at.desc()).limit(limit)))
