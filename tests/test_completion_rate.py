"""U14/M5 回归测试：完成率 overall 与 by_stage 口径统一（全部历史计划汇总）。

验证行为（缺陷 M5 + 用户拍板：统一为全部历史计划汇总）：
- 旧实现 overall 只统计当前计划的任务，by_stage 统计全部历史 -> 两口径不一致；
- 修复后：overall 统计该学生全部历史计划的任务（progress_of 默认 scope="all"），
  与 by_stage 同口径；旧计划口径以 scope="current" 保留。
"""
from __future__ import annotations

from tests.conftest import _days_from_today, valid_plan_json


def _save_requirement(client, student, fake_llm):
    """存一份有效需求（确认计划的前置条件）。"""
    fake_llm["extract"].script_json([])            # 需求落库的记忆抽取：无候选
    r = client.post("/api/v1/requirements",
                    json={"learning_goal": "三个月掌握 Python 基础",
                          "current_level": "零基础",
                          "target_date": _days_from_today(90),
                          "daily_minutes": 120, "weak_topics": []},
                    headers=student["headers"])
    assert r.status_code == 200, r.text


def test_overall_matches_by_stage_scope(client, student, confirmed_plan, fake_llm):
    """学生有两条计划：旧计划完成 1/3，新计划完成 1/2。

    断言：overall 覆盖全部历史（5 任务、完成 2、完成率 0.4），
    且与 by_stage 各阶段合计完全一致（口径统一的回归点）。
    """
    # ---- 旧计划（confirmed_plan 夹具，3 任务）：完成第 1 个 ----
    old_tid = confirmed_plan["tasks"][0]["task_id"]
    fake_llm["extract"].script_json([])            # task_done 记忆抽取：无候选
    r = client.patch(f"/api/v1/tasks/{old_tid}/status",
                     json={"status": "done"}, headers=student["headers"])
    assert r.status_code == 200, r.text

    # ---- 新计划（2 任务，阶段名不同）：走完整 生成 -> 确认 流程 ----
    _save_requirement(client, student, fake_llm)
    payload = valid_plan_json()
    payload["stages"] = [payload["stages"][0]]     # 只留一个阶段（2 个任务）
    payload["stages"][0]["stage_name"] = "冲刺阶段"
    for t in payload["stages"][0]["tasks"]:
        t["stage"] = "冲刺阶段"
    fake_llm["plan"].script_json(payload)
    r = client.post("/api/v1/plans/generate", headers=student["headers"])
    assert r.status_code == 200, r.text
    draft_id = r.json()["data"]["draft_id"]
    fake_llm["extract"].script_json([])            # plan_confirmed 记忆抽取
    r = client.post(f"/api/v1/plans/drafts/{draft_id}/confirm",
                    headers=student["headers"])
    assert r.status_code == 200, r.text

    # 新计划：完成第 1 个任务
    tasks = client.get("/api/v1/tasks",
                       headers=student["headers"]).json()["data"]["items"]
    new_tasks = [t for t in tasks if t["stage"] == "冲刺阶段"]
    assert len(new_tasks) == 2
    fake_llm["extract"].script_json([])
    r = client.patch(f"/api/v1/tasks/{new_tasks[0]['task_id']}/status",
                     json={"status": "done"}, headers=student["headers"])
    assert r.status_code == 200, r.text

    # ---- 断言：overall 与 by_stage 口径一致 ----
    d = client.get("/api/v1/tasks/progress",
                   headers=student["headers"]).json()["data"]
    overall, by_stage = d["overall"], d["by_stage"]

    # overall 统计全部历史计划（2+3=5 任务，完成 2）
    assert overall["total"] == 5
    assert overall["done"] == 2
    assert overall["completion_rate"] == 0.4

    # by_stage 各阶段合计与 overall 完全一致（M5 的核心回归点）
    assert sum(s["total"] for s in by_stage.values()) == overall["total"]
    assert sum(s["done"] for s in by_stage.values()) == overall["done"]
    # 数值可预期：两个阶段各完成 1
    assert by_stage["基础阶段"]["done"] == 1
    assert by_stage["冲刺阶段"]["done"] == 1


def test_scope_current_keeps_current_plan_view(client, student, confirmed_plan,
                                               fake_llm):
    """scope="current" 保留旧口径（当前计划），供需要单计划视图的调用方使用。"""
    from db.orm import SessionLocal
    from services.progress_service import progress_of

    # 标记 1 个任务完成（旧计划 1/3）
    old_tid = confirmed_plan["tasks"][0]["task_id"]
    fake_llm["extract"].script_json([])
    client.patch(f"/api/v1/tasks/{old_tid}/status",
                 json={"status": "done"}, headers=student["headers"])

    with SessionLocal() as db:
        all_view = progress_of(db, student["id"], scope="all")
        cur_view = progress_of(db, student["id"],
                               plan_id=confirmed_plan["plan_id"], scope="current")
    assert all_view["done"] == 1 and all_view["total"] == 3   # 本例只有一条计划，两者同值
    assert cur_view["total"] == 3
