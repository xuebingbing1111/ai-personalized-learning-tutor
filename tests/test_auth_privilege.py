"""U05：注册提权防护与教师只读豁免测试（缺陷 H1）。

验证的行为：
1. 注册请求带 role=teacher → 服务端静默忽略，账号实际是 student，无法只读他人 overview；
2. db/seed_teacher.py 创建的 demo 教师 → 可只读他人 overview（教师豁免规则仍有效），且脚本幂等；
3. 学生 A 读学生 B overview 仍被拒（现有隔离规则回归）。
"""
from __future__ import annotations

import uuid


def test_register_with_role_teacher_is_downgraded(client, student):
    """用例1：注册带 role=teacher 必须被静默降级为 student，提权路径被封死。"""
    name = f"evil_{uuid.uuid4().hex[:8]}"
    r = client.post("/api/v1/auth/register",
                    json={"name": name, "password": "pass12345",
                          "level": "零基础", "role": "teacher"})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    # 静默忽略策略：请求成功，但服务端强制创建 student 账号
    assert d["role"] == "student"

    # 提权失败：该"自封教师"的账号不能只读他人 overview
    r2 = client.get(f"/api/v1/students/{student['id']}/overview",
                    headers={"Authorization": f"Bearer {d['access_token']}"})
    assert r2.status_code == 403


def test_seeded_teacher_can_read_any_overview(client, student):
    """用例2：seed 脚本创建的合法教师可只读任意学生 overview（豁免规则仍有效）；
    同时验证脚本幂等：连跑两次不报错、不重复建号。"""
    from sqlalchemy import func, select

    from db.orm import SessionLocal, Student
    from db.seed_teacher import main as seed_teacher

    seed_teacher()
    seed_teacher()                      # 幂等：重复执行应安全
    with SessionLocal() as db:
        count = db.scalar(select(func.count()).select_from(Student)
                          .where(Student.name == "teacher_demo"))
        assert count == 1, "teacher_demo 必须只有一条记录（幂等）"
        row = db.scalar(select(Student).where(Student.name == "teacher_demo"))
        assert row is not None and row.role == "teacher"

    r = client.post("/api/v1/auth/login",
                    json={"name": "teacher_demo", "password": "teach123456"})
    assert r.status_code == 200, r.text
    token = r.json()["data"]["access_token"]
    r2 = client.get(f"/api/v1/students/{student['id']}/overview",
                    headers={"Authorization": f"Bearer {token}"})
    assert r2.status_code == 200, r2.text


def test_student_cannot_read_other_overview(client, student, student_b):
    """用例3（回归）：学生 A 读学生 B 的 overview 仍被拒（403）。"""
    r = client.get(f"/api/v1/students/{student_b['id']}/overview",
                   headers=student["headers"])
    assert r.status_code == 403
