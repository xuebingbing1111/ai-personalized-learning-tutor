"""仓储层：数据访问的唯一入口。

★ 铁律（EDU-BR-005 / EDU-BR-012 / EDU-FR-018）：
   凡是学生私有数据，student_id 必须是必填参数，并在 SQL 里参与过滤。
   禁止提供"不带 student_id 的按主键查询"这类危险方法。
"""
from __future__ import annotations

import json

from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from db.orm import (AuditLog, Conversation, Course, DraftPlan, LearningPlan,
                    LearningTask, MemoryEvent, Message, MessageAttachment,
                    ModelConfig, Requirement, Student, UserMemory, new_id,
                    now_iso)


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
               end_date: str, status: str = "formal",
               daily_minutes: int | None = None) -> LearningPlan:
        """创建正式计划。

        参数 daily_minutes：U13/M4 初值——需求解析采集了每日时长则回填采集值，
        否则由调用方传 DEFAULT_DAILY_MINUTES；传 None 保持旧行为（历史兼容）。
        """
        p = LearningPlan(student_id=student_id, goal=goal, start_date=start_date,
                         end_date=end_date, status=status,
                         daily_minutes=daily_minutes)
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
                # U15/M6：任务显式 course_id（调用方已做过合法性过滤，缺省为 NULL）
                course_id=t.get("course_id"),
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

    @staticmethod
    def update_title(db: Session, session_id: str, student_id: str, title: str) -> bool:
        """重命名会话标题（R01）。

        安全红线：session_id 与 student_id 双条件归属过滤——学生 A 无法改学生 B
        的会话（越权场景 get 返回 None → False，API 层转 404/2003，
        与「不存在」同话术，不泄露会话存在性）。

        返回 True=改名成功；False=会话不存在或不属于该学生。
        """
        c = ConversationRepo.get(db, session_id, student_id)
        if not c:
            return False
        c.title = title
        db.commit()
        return True


class MessageRepo:
    @staticmethod
    def add(db: Session, session_id: str, role: str, content: str,
            commit: bool = True) -> Message:
        """写入一条消息。

        参数 commit：U10/M7 事务贯穿用——API 层需要把「用户消息 -> LLM ->
        助手消息 -> 审计」放进同一事务时传 commit=False，由调用方统一
        commit/rollback；默认 True 保持其它调用点行为不变。
        """
        m = Message(session_id=session_id, role=role, content=content)
        db.add(m)
        if commit:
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
        """按 (student_id, memory_type, memory_key) 去重写入；返回 (对象, 动作)。

        U08/M2：改为【原子 upsert】——SQLite INSERT ... ON CONFLICT DO UPDATE，
        冲突目标匹配部分唯一索引 uq_user_memory_student_type_key
        （仅约束 is_active=1 的行）。并发调用时即使两线程同时通过前置检查，
        数据库层面的唯一索引也保证最终只剩 1 条活跃记忆（唯一索引兜底）。

        动作标签（create/update）由前置查询判定，仅用于前端展示与留痕；
        并发极端情况下标签可能失真，但数据正确性由唯一索引保证。
        保留归属校验：student_id 是必填过滤维度，永不合并他人记忆。
        """
        emb_json = json.dumps(embedding) if embedding else None
        now = now_iso()

        # 前置查询只决定动作标签；真正的去重正确性由唯一索引 + 原子写保证
        existing = db.scalar(select(UserMemory.memory_id).where(
            UserMemory.student_id == student_id,
            UserMemory.memory_type == memory_type,
            UserMemory.memory_key == memory_key,
            UserMemory.is_active.is_(True)))
        action = "update" if existing is not None else "create"

        insert_stmt = sqlite_insert(UserMemory).values(
            student_id=student_id, memory_type=memory_type,
            memory_key=memory_key, content=content, embedding=emb_json,
            confidence=confidence, is_active=True,
            updated_at=now, created_at=now)

        # 冲突时只更新内容类字段；embedding 缺省时保留旧向量（与旧语义一致）
        update_values: dict = {"content": content, "confidence": confidence,
                               "updated_at": now}
        if emb_json:
            update_values["embedding"] = emb_json
        stmt = insert_stmt.on_conflict_do_update(
            index_elements=["student_id", "memory_type", "memory_key"],
            index_where=text("is_active = 1"),
            set_=update_values,
        )
        db.execute(stmt)

        # 取回归属该学生的唯一活跃记忆行（不依赖 RETURNING，兼容旧 SQLite）
        mem = db.scalar(select(UserMemory).where(
            UserMemory.student_id == student_id,
            UserMemory.memory_type == memory_type,
            UserMemory.memory_key == memory_key,
            UserMemory.is_active.is_(True)))
        db.commit()
        return mem, action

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


# ------------------------------------------------------------------ 模型配置
class ModelConfigRepo:
    """学生自配模型配置仓储（PLAN_AI导师界面升级 M03）。

    ★ 安全红线：所有方法 student_id 必填并参与过滤；get_owned 双条件查询，
      越权访问自然返回 None（与 RequirementRepo.get 同模式，EDU-BR-005）。
    """

    @staticmethod
    def list_by_student(db: Session, student_id: str) -> list[ModelConfig]:
        """列出本人全部配置（按创建时间升序，便于前端稳定排序）。"""
        return list(db.scalars(select(ModelConfig).where(
            ModelConfig.student_id == student_id)
            .order_by(ModelConfig.created_at)))

    @staticmethod
    def count_by_student(db: Session, student_id: str) -> int:
        """统计本人配置条数（API 层做 ≤10 上限校验，Repo 只管数据）。"""
        return db.scalar(select(func.count()).select_from(ModelConfig).where(
            ModelConfig.student_id == student_id)) or 0

    @staticmethod
    def get_owned(db: Session, config_id: str, student_id: str) -> ModelConfig | None:
        """按 config_id + student_id 双条件查询（越权返回 None → 404）。"""
        return db.scalar(select(ModelConfig).where(
            ModelConfig.config_id == config_id,
            ModelConfig.student_id == student_id))

    @staticmethod
    def get_active(db: Session, student_id: str) -> ModelConfig | None:
        """取本人当前激活的配置（chat 链查询入口；无激活返回 None → 走默认模型）。"""
        return db.scalar(select(ModelConfig).where(
            ModelConfig.student_id == student_id,
            ModelConfig.is_active.is_(True)))

    @staticmethod
    def create(db: Session, *, student_id: str, name: str, model_name: str,
               base_url: str, api_key: str, is_active: bool = False) -> ModelConfig:
        """新增配置。

        约束：数量上限（≤10）由 API 层校验后调用；新增默认不激活
        （is_active=False），激活走 set_active 保证唯一性事务。
        """
        cfg = ModelConfig(student_id=student_id, name=name, model_name=model_name,
                          base_url=base_url, api_key=api_key, is_active=is_active)
        db.add(cfg)
        db.commit()
        return cfg

    @staticmethod
    def update(db: Session, config_id: str, student_id: str,
               **fields) -> ModelConfig | None:
        """更新本人配置的允许字段（name/model_name/base_url/api_key/is_active）。

        维护 updated_at 审计时间；api_key 的「脱敏值不覆盖」保护在 API 层完成
        （Repo 层信任传入字段），这里只负责持久化。
        """
        cfg = ModelConfigRepo.get_owned(db, config_id, student_id)
        if not cfg:
            return None
        for k, v in fields.items():
            # api_key 特殊保护：显式传 None/空串一律忽略（宁可少改不误改）
            if hasattr(cfg, k) and v is not None and v != "":
                setattr(cfg, k, v)
        cfg.updated_at = now_iso()
        db.commit()
        return cfg

    @staticmethod
    def delete(db: Session, config_id: str, student_id: str) -> bool:
        """删除本人配置（物理删除；若是 active，行被删除后本人自然无 active）。

        返回 False 表示不存在或不属于本人（API 层转 404）。
        """
        cfg = ModelConfigRepo.get_owned(db, config_id, student_id)
        if not cfg:
            return False
        db.delete(cfg)
        db.commit()
        return True

    @staticmethod
    def set_active(db: Session, config_id: str, student_id: str) -> ModelConfig | None:
        """切换本人当前激活配置（同事务：先清本人全部 active → 再设目标 active）。

        为什么放在 Repo 层单事务：清旧 + 设新两步必须原子完成，否则中间态
        出现「0 条 active」或（并发时）「2 条 active」。先清后设顺序执行 +
        部分唯一索引 uq_model_config_active 兜底，双保险。
        返回 None 表示 config_id 不存在或不属于本人（API 层转 404）。
        """
        cfg = ModelConfigRepo.get_owned(db, config_id, student_id)
        if not cfg:
            return None
        # 第一步：清空本人全部激活标记。用批量 UPDATE 语句【立即执行】，
        # 而非 ORM 属性赋值——因为 unit of work 对同一表的 UPDATE 顺序不保证
        # 按代码顺序 flush，可能出现「设新 active」先于「清旧 active」执行，
        # 撞部分唯一索引 uq_model_config_active；批量语句绕过 flush 排序，
        # 在 SQL 层面严格保证先清后设。
        db.execute(update(ModelConfig).where(
            ModelConfig.student_id == student_id,
            ModelConfig.is_active.is_(True)).values(is_active=False))
        # 第二步：设置目标（同事务内，统一 commit）
        cfg.is_active = True
        cfg.updated_at = now_iso()
        db.commit()
        return cfg

    @staticmethod
    def clear_active(db: Session, student_id: str) -> int:
        """清除本人的激活标记，对话回退系统默认模型。

        Args:
            db: 数据库会话。
            student_id: 本人 ID（安全红线：只清本人的，不碰他人）。

        Returns:
            被清除的激活配置数量（0 = 本来就没有激活配置，幂等）。
        """
        res = db.execute(update(ModelConfig).where(
            ModelConfig.student_id == student_id,
            ModelConfig.is_active.is_(True)).values(is_active=False))
        db.commit()
        return res.rowcount


# ------------------------------------------------------------------ 附件
class AttachmentRepo:
    """消息附件仓储（PLAN_对话能力升级 A01/A04）。

    ★ 安全红线：所有方法 student_id 必填并参与过滤；get_owned 双条件查询，
      越权访问自然返回 None（→ 404），与 ModelConfigRepo.get_owned 同模式。
    """

    @staticmethod
    def create(db: Session, *, student_id: str, filename: str, mime: str,
               kind: str, size: int, path: str,
               message_id: str | None = None,
               commit: bool = True) -> MessageAttachment:
        """新增附件行（上传时调用；message_id 默认 NULL = 先传后绑）。

        参数 commit：附件默认独立提交（上传不属于 chat 事务）；
        传 commit=False 供未来需要把上传并入更大事务的场景预留。
        """
        att = MessageAttachment(student_id=student_id, message_id=message_id,
                                filename=filename, mime=mime, kind=kind,
                                size=size, path=path)
        db.add(att)
        if commit:
            db.commit()
        return att

    @staticmethod
    def get_owned(db: Session, attachment_id: str,
                  student_id: str) -> MessageAttachment | None:
        """attachment_id + student_id 双条件查询（越权返回 None → 404）。"""
        return db.scalar(select(MessageAttachment).where(
            MessageAttachment.attachment_id == attachment_id,
            MessageAttachment.student_id == student_id))

    @staticmethod
    def get_owned_many(db: Session, attachment_ids: list[str],
                       student_id: str) -> list[MessageAttachment]:
        """按 id 批量取【本人】附件，结果按传入顺序排列。

        归属校验约定（安全红线）：调用方必须比对返回数量与去重后的请求数量，
        数量不一致说明有不存在或非本人的 id → 一律 404 拒绝（不部分放行）。
        """
        if not attachment_ids:
            return []
        rows = list(db.scalars(select(MessageAttachment).where(
            MessageAttachment.attachment_id.in_(list(set(attachment_ids))),
            MessageAttachment.student_id == student_id)))
        by_id = {r.attachment_id: r for r in rows}
        # 按传入顺序返回，保证消息构造与绑定顺序可预期
        return [by_id[i] for i in attachment_ids if i in by_id]

    @staticmethod
    def bind_message(db: Session, attachment_ids: list[str], student_id: str,
                     message_id: str) -> int:
        """把本人附件绑定到指定消息（回填 message_id）。

        事务语义：立即执行 UPDATE 但【不 commit】——由调用方（chat 端点）
        的单事务统一提交/回滚（U10/M7 语义）；LLM 异常回滚时绑定一并撤销。
        用 UPDATE 语句而非 ORM 属性赋值：立即落 SQL，避免 flush 排序歧义。
        """
        if not attachment_ids:
            return 0
        res = db.execute(update(MessageAttachment).where(
            MessageAttachment.attachment_id.in_(list(attachment_ids)),
            MessageAttachment.student_id == student_id).values(
            message_id=message_id))
        return res.rowcount

    @staticmethod
    def list_by_message_ids(db: Session, student_id: str,
                            message_ids: list[str]) -> dict[str, list]:
        """按消息 id 批量取本人附件，返回 {message_id: [附件, ...]}。

        用于 GET messages 回显附件元数据；student_id 过滤保证只回显本人附件。
        """
        if not message_ids:
            return {}
        rows = list(db.scalars(select(MessageAttachment).where(
            MessageAttachment.message_id.in_(list(set(message_ids))),
            MessageAttachment.student_id == student_id)
            .order_by(MessageAttachment.created_at)))
        grouped: dict[str, list] = {}
        for r in rows:
            grouped.setdefault(r.message_id, []).append(r)
        return grouped

    @staticmethod
    def total_size(db: Session, student_id: str) -> int:
        """本人全部附件的总字节数（配额校验用，A02：每人 100MB）。"""
        return db.scalar(select(func.coalesce(
            func.sum(MessageAttachment.size), 0)).where(
            MessageAttachment.student_id == student_id)) or 0

    @staticmethod
    def count_by_student(db: Session, student_id: str) -> int:
        """本人附件总个数（数量上限校验用，A02：每人 50 个）。"""
        return db.scalar(select(func.count()).select_from(MessageAttachment)
                         .where(MessageAttachment.student_id == student_id)) or 0


# ------------------------------------------------------------------ 审计
class AuditRepo:
    @staticmethod
    def log(db: Session, *, action: str, student_id: str | None = None,
            actor: str = "system", target: str | None = None,
            detail: str | None = None, commit: bool = True) -> AuditLog:
        """写审计日志。

        参数 commit：U10/M7 事务贯穿用——API 层把审计与消息写入放进同一
        事务时传 commit=False，由调用方统一 commit/rollback。
        """
        a = AuditLog(student_id=student_id, actor=actor, action=action,
                     target=target, detail=detail)
        db.add(a)
        if commit:
            db.commit()
        return a

    @staticmethod
    def list_of(db: Session, student_id: str | None = None, limit: int = 100):
        stmt = select(AuditLog)
        if student_id:
            stmt = stmt.where(AuditLog.student_id == student_id)
        return list(db.scalars(stmt.order_by(AuditLog.created_at.desc()).limit(limit)))
