"""认证接口：注册 / 登录（EDU-FR-012）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from api.envelope import ok
from core.deps import get_current_user
from core.errors import BusinessRuleError, UnauthorizedError
from core.security import create_token, hash_password, verify_password
from db.orm import Student, get_db
from db.repositories import StudentRepo
from models.api import LoginIn, RegisterIn

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/register")
def register(body: RegisterIn, db: Session = Depends(get_db)) -> dict:
    """注册（U04/H1 安全加固：注册一律创建学生账号）。

    请求体中的 role 字段被【静默忽略】（对旧前端兼容），服务端无条件
    role='student'，封死"自选教师角色越权只读他人档案"的入口；
    教师账号只能由 db/seed_teacher.py 离线创建（仅演示）。
    """
    if StudentRepo.get_by_name(db, body.name) is not None:
        raise BusinessRuleError(f"用户名「{body.name}」已被注册，请换一个")
    stu = StudentRepo.create(db, name=body.name, level=body.level,
                             role="student",          # 强制 student，忽略 body.role
                             password_hash=hash_password(body.password))
    token = create_token(stu.student_id, stu.role)
    return ok({"student_id": stu.student_id, "name": stu.name, "role": stu.role,
               "access_token": token, "token_type": "bearer"},
              message="注册成功")


@router.post("/login")
def login(body: LoginIn, db: Session = Depends(get_db)) -> dict:
    stu = StudentRepo.get_by_name(db, body.name)
    if stu is None or not verify_password(body.password, stu.password_hash):
        raise UnauthorizedError("用户名或密码不正确")
    token = create_token(stu.student_id, stu.role)
    return ok({"student_id": stu.student_id, "name": stu.name, "role": stu.role,
               "access_token": token, "token_type": "bearer"},
              message="登录成功")


@router.get("/me")
def me(user: Student = Depends(get_current_user)) -> dict:
    return ok({"student_id": user.student_id, "name": user.name,
               "level": user.level, "role": user.role,
               "created_at": user.created_at})
