"""课程业务逻辑（EDU-FR-007 / EDU-BR-003）。"""
from __future__ import annotations

from sqlalchemy.orm import Session

from db.repositories import CourseRepo


def resolve_plan_courses(db: Session, tasks) -> list:
    """解析一份计划实际涉及的课程集合（先修校验的输入，U16/M6 唯一实现点）。

    判定规则（用户拍板 M6 方案）：
    1. 任务显式 course_id 优先——且必须是有效课程目录中的 ID 才采信
       （防御模型编造 ID）；多个任务命中同一课程自动去重；
    2. 任务无 course_id（旧数据）或 ID 非法 -> 降级用标题 substring 匹配
       （课程名或课程 ID 出现在标题中，与旧行为完全一致，保证回退兼容）。

    参数 tasks：可迭代的任务对象，仅需暴露 .title 与可选 .course_id
    （PlanTask 草稿任务 / LearningTask ORM 任务均满足）。
    返回：命中的 Course ORM 对象列表（供 validate_plan 查先修关系）。
    """
    courses = CourseRepo.all_active(db)
    chosen_ids: set[str] = set()
    for t in tasks:
        cid = getattr(t, "course_id", None)
        if cid and any(c.course_id == cid for c in courses):
            # 显式 ID 且合法 -> 直接采信（泛化标题也能正确关联，M6 核心回归点）
            chosen_ids.add(cid)
            continue
        # 降级路径：旧数据无 course_id / ID 非法 -> 标题 substring 匹配
        for c in courses:
            if c.course_id in t.title or c.name in t.title:
                chosen_ids.add(c.course_id)
    return [c for c in courses if c.course_id in chosen_ids]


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
