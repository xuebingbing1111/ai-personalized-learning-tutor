"""U12/U13 回归测试：LearningPlan.daily_minutes 列 + adjust 真正写库 + 初值回填。

验证行为（缺陷 M4）：
- 旧实现 adjust 端点对 new_daily_minutes 是自赋值空操作（FR-013 未落地）；
- 修复后：adjust 把值持久化到 learning_plan.daily_minutes；
- 计划创建（confirm 落库）时写初值：需求解析已采集每日时长则回填，
  否则取配置 DEFAULT_DAILY_MINUTES（默认 60）；
- 历史兼容：旧数据 daily_minutes 为 NULL 时相关接口不报错。
"""
from __future__ import annotations

from sqlalchemy import select

from db.orm import LearningPlan, SessionLocal


def _get_plan(plan_id: str) -> LearningPlan:
    """直接查库取计划行（验证持久化结果，而非只看接口回显）。"""
    with SessionLocal() as db:
        return db.scalar(select(LearningPlan).where(LearningPlan.plan_id == plan_id))


def test_config_has_default_daily_minutes():
    """U12：新增配置 DEFAULT_DAILY_MINUTES，默认 60。"""
    from core.config import settings
    assert settings.default_daily_minutes == 60


def test_adjust_writes_daily_minutes(client, student, confirmed_plan):
    """① adjust 传 new_daily_minutes=240 后，库中值确实变为 240。"""
    r = client.post("/api/v1/plans/current/adjust",
                    json={"reason": "工作日空闲时间变多",
                          "new_daily_minutes": 240},
                    headers=student["headers"])
    assert r.status_code == 200, r.text
    assert _get_plan(confirmed_plan["plan_id"]).daily_minutes == 240


def test_plan_created_with_initial_daily_minutes(client, student, confirmed_plan):
    """② 创建计划后 daily_minutes 有初值（需求采集值 120 回填）。"""
    # confirmed_plan 夹具存需求时 daily_minutes=120 -> 初值应为 120
    assert _get_plan(confirmed_plan["plan_id"]).daily_minutes == 120


def test_null_daily_minutes_backward_compatible(client, student, confirmed_plan):
    """③ 历史兼容：daily_minutes 为 NULL 的旧数据不报错。

    迁移前的旧行该列为 NULL，计划详情 / 进度统计等读取路径必须能容忍。
    """
    with SessionLocal() as db:
        p = db.get(LearningPlan, confirmed_plan["plan_id"])
        p.daily_minutes = None
        db.commit()

    r = client.get("/api/v1/plans/current", headers=student["headers"])
    assert r.status_code == 200, r.text
    r = client.get("/api/v1/tasks/progress", headers=student["headers"])
    assert r.status_code == 200, r.text
