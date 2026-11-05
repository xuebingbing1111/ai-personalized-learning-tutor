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
    if StudentRepo.get_by_name(db, body.name) is not None:
        raise BusinessRuleError(f"用户名「{body.name}」已被注册，请换一个")
    stu = StudentRepo.create(db, name=body.name, level=body.level,
                             role=body.role,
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
