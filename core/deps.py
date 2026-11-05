"""FastAPI 依赖：数据库会话、当前用户、当前学生 ID。"""
from __future__ import annotations

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from core.errors import ForbiddenError, UnauthorizedError
from core.security import decode_token
from db.orm import Student, get_db
from db.repositories import StudentRepo


def get_current_user(authorization: str | None = Header(default=None),
                     db: Session = Depends(get_db)) -> Student:
    """从 Authorization: Bearer <token> 解析当前用户。"""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise UnauthorizedError("请先登录")
    token = authorization.split(" ", 1)[1].strip()
    payload = decode_token(token)
    stu = StudentRepo.get_by_id(db, payload["sub"])
    if stu is None:
        raise UnauthorizedError("登录身份已失效，请重新登录")
    return stu


def get_current_student(user: Student = Depends(get_current_user)) -> Student:
    """要求当前身份是学生（教师账号调用学生接口时给出明确提示）。"""
    if user.role != "student":
        raise ForbiddenError("该功能仅学生账号可用")
    return user


def get_current_student_id(user: Student = Depends(get_current_student)) -> str:
    return user.student_id
