"""课程接口（EDU-FR-005/006/007）+ 教师只读视图。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from api.envelope import ok, page
from core.deps import get_current_student, get_current_user
from db.orm import Student, get_db
from db.repositories import CourseRepo
from services.course_service import build_dependency_chain, check_prerequisites

router = APIRouter(prefix="/api/v1/courses", tags=["courses"])


@router.get("")
def search(keyword: str | None = Query(default=None, max_length=50),
           category: str | None = Query(default=None, max_length=30),
           user: Student = Depends(get_current_user),
           db: Session = Depends(get_db)) -> dict:
    """FR-005：课程查询（登录即可看，含先修要求与章节）。"""
    rows = CourseRepo.search(db, keyword=keyword, category=category)
    return page([{
        "course_id": c.course_id, "name": c.name, "category": c.category,
        "total_minutes": c.total_minutes,
        "prerequisites": c.prerequisite_list,
        "chapters": c.chapter_list,
        # R03：外部教程链接（ORM 层 JSON 解析为 [{name,url}]，坏数据容忍为 []）
        "resources": c.course_resource_list,
    } for c in rows])


@router.get("/{course_id}/chain")
def chain(course_id: str,
          user: Student = Depends(get_current_user),
          db: Session = Depends(get_db)) -> dict:
    """FR-007：先修链展开。"""
    return ok(build_dependency_chain(db, course_id))


@router.get("/{course_id}/prerequisite-check")
def prereq_check(course_id: str,
                 student: Student = Depends(get_current_student),
                 db: Session = Depends(get_db)) -> dict:
    """FR-007：学生视角的先修检查（按学生水平粗判 + 完整清单）。"""
    return ok(check_prerequisites(db, course_id, student.level or ""))
