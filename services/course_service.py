"""课程业务逻辑（EDU-FR-007 / EDU-BR-003）。"""
from __future__ import annotations

from sqlalchemy.orm import Session

from db.repositories import CourseRepo


def build_dependency_chain(db: Session, course_id: str) -> dict:
    """递归展开先修链（带环检测，防止课程数据配置错误导致死循环）。"""
    seen: set[str] = set()

    def walk(cid: str, depth: int = 0) -> dict:
        if cid in seen or depth > 8:
            return {"course_id": cid, "name": "(循环依赖或层级过深)", "prerequisites": []}
        seen.add(cid)
        c = CourseRepo.get(db, cid)
        if c is None:
            return {"course_id": cid, "name": "(课程不存在)", "prerequisites": []}
        return {"course_id": c.course_id, "name": c.name,
                "prerequisites": [walk(p, depth + 1) for p in c.prerequisite_list]}

    return walk(course_id)


def check_prerequisites(db: Session, course_id: str, student_level: str) -> dict:
    """检查学生的先修是否齐备（教学版按"学生水平描述"粗略判断 + 返回完整先修清单）。

    真实项目应查询学生的历史学习记录来判断，这里给出可扩展的骨架。
    """
    course = CourseRepo.get(db, course_id)
    required = course.prerequisite_list if course else []
    level = (student_level or "").lower()
    missing = []
    for pre_id in required:
        pre = CourseRepo.get(db, pre_id)
        pre_name = pre.name if pre else pre_id
        # 教学判定：学生水平里提到了该课程名或"有基础"，就认为已具备
        if pre and (pre.name.lower() in level or "有基础" in level or "熟练" in level):
            continue
        missing.append({"course_id": pre_id, "name": pre_name})

    advice = ("先修课程已齐备，可以安排该课程" if not missing
              else "建议先补齐：" + "、".join(m["name"] for m in missing))
    return {"course_id": course_id, "required": required, "missing": missing,
            "advice": advice}
