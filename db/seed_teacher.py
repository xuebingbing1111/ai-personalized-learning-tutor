"""创建/更新演示教师账号（U04/H1 配套）。

⚠️ 仅演示：固定用户名/密码的 demo 教师账号，绝不可用于生产环境。
   生产环境教师账号应由管理员体系/审批流程创建。

设计要点：
1. 注册接口已封死 role=teacher 入口（U04），教师账号只能由此脚本离线创建；
2. 幂等：重复执行时更新（角色/密码）而不是重复建号；
3. 用法：conda 环境下执行  python -m db.seed_teacher
"""
from __future__ import annotations

from sqlalchemy import func, select

from core.security import hash_password
from db.orm import Student, SessionLocal, init_db, new_id

# 演示账号固定凭据（仅演示，勿用于生产）
DEMO_TEACHER_NAME = "teacher_demo"
DEMO_TEACHER_PASSWORD = "teach123456"


def main() -> None:
    """幂等地创建/更新 demo 教师账号。

    - 不存在 → 创建 role='teacher' 的账号；
    - 已存在 → 更新 role 与密码哈希（保证密码始终与脚本声明一致，
      避免演示时"密码被改过登不上"）。
    """
    init_db()
    password_hash = hash_password(DEMO_TEACHER_PASSWORD)
    with SessionLocal() as db:
        stu = db.scalar(select(Student).where(Student.name == DEMO_TEACHER_NAME))
        if stu is None:
            db.add(Student(student_id=new_id("stu"), name=DEMO_TEACHER_NAME,
                           level=None, role="teacher",
                           password_hash=password_hash))
        else:
            stu.role = "teacher"
            stu.password_hash = password_hash
        db.commit()

        # 幂等自证：同名账号必须只有一条（历史数据万一重复时提前暴露）
        count = db.scalar(select(func.count()).select_from(Student)
                          .where(Student.name == DEMO_TEACHER_NAME))
        if count != 1:
            raise RuntimeError(
                f"teacher_demo 存在 {count} 条记录，请人工清理后再运行本脚本")
    print(f"已创建/更新演示教师账号：{DEMO_TEACHER_NAME}（仅演示，勿用于生产）")


if __name__ == "__main__":
    main()
