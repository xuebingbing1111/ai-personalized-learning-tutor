"""权限判定（EDU-BR-005 的唯一实现点）。

原则：
1. 学生只能访问自己的数据；
2. 教师可以"读"任意学生数据（教学版简化），但不可替学生改任务状态等写操作；
3. 所有判定集中在这里，接口里只调用，不自己写 if。
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from core.errors import ForbiddenError, NotFoundError
from db.orm import Student
from db.repositories import ConversationRepo, PlanRepo, StudentRepo


def _get_actor(db: Session, actor_id: str) -> Student:
    stu = StudentRepo.get_by_id(db, actor_id)
    if stu is None:
        raise NotFoundError("当前登录身份不存在，请重新登录")
    return stu


def is_teacher(db: Session, actor_id: str) -> bool:
    return _get_actor(db, actor_id).role == "teacher"


def require_self_or_teacher(db: Session, actor_id: str, target_student_id: str) -> None:
    """读操作：本人或教师均可。"""
    if actor_id == target_student_id:
        return
    if is_teacher(db, actor_id):
        return
    raise ForbiddenError("你没有权限访问其他学生的学习资料")


def require_self(db: Session, actor_id: str, target_student_id: str) -> None:
    """写操作：只有本人可改（教师也不行 —— 教学版收紧策略，易于验收）。"""
    if actor_id != target_student_id:
        raise ForbiddenError("只有学生本人可以修改自己的学习记录")


def require_plan_owner(db: Session, plan_id: str, actor_id: str):
    """计划归属校验：查不到或不属于本人 -> 404/403，且不泄露"是否存在"。"""
    plan = PlanRepo.get(db, plan_id, actor_id)
    if plan is None:
        if is_teacher(db, actor_id):
            raise ForbiddenError("教师账号不能直接操作学生学习记录")
        raise NotFoundError("未找到该学习计划，或你没有权限访问它")
    return plan


def require_session_owner(db: Session, session_id: str, actor_id: str):
    conv = ConversationRepo.get(db, session_id, actor_id)
    if conv is None:
        raise NotFoundError("未找到该会话，或你没有权限访问它")
    return conv
