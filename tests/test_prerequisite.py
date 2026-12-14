"""U15/U16/M6 回归测试：先修校验按 course_id 优先 + 无 ID 时标题降级。

验证行为（缺陷 M6 + 用户拍板：course_id 无法关联的旧数据置 NULL，保留标题
字符串匹配作为降级）：
- 旧实现靠「课程名是否出现在任务标题」判定计划涉及哪些课程，泛化标题
  （不含课程名）会漏校先修关系；
- 修复后：任务显式 course_id 优先（且必须是目录中的合法 ID 才采信）；
  无 course_id 的旧数据降级用标题 substring 匹配，行为不回退。

验证手段：生成草稿（必须合法才能拿到 draft_id）-> 确认时提交微调后的
payload 触发确认前再校验，观察先修校验结果。
"""
from __future__ import annotations

from tests.conftest import _days_from_today, valid_plan_json


def _prepare(client, student, fake_llm, payload: dict) -> str:
    """存需求 -> 生成草稿 -> 返回 draft_id（生成的草稿必须合法，校验在 confirm 端做）。"""
    fake_llm["extract"].script_json([])
    r = client.post("/api/v1/requirements",
                    json={"learning_goal": "三个月掌握 Python",
                          "current_level": "零基础",
                          "target_date": _days_from_today(90),
                          "daily_minutes": 120, "weak_topics": []},
                    headers=student["headers"])
    assert r.status_code == 200, r.text
    fake_llm["plan"].script_json(payload)
    r = client.post("/api/v1/plans/generate", headers=student["headers"])
    assert r.status_code == 200, r.text
    return r.json()["data"]["draft_id"]


def _generalized_payload() -> dict:
    """泛化标题（不含任何课程名/课程 ID）+ 显式 course_id 的合法计划。

    3 个任务：2 个 c_py_01（基础阶段）+ 1 个 c_py_02（进阶阶段）。
    c_py_02 的先修是 c_py_01，两者都在计划中 -> 应校验通过。
    """
    p = valid_plan_json()
    course_ids = ["c_py_01", "c_py_01", "c_py_02"]
    i = 0
    for stage in p["stages"]:
        for t in stage["tasks"]:
            t["title"] = f"第{i + 1}项：完成指定章节练习与作业"    # 泛化标题
            t["course_id"] = course_ids[i]
            i += 1
    return p


def test_valid_course_ids_pass_and_persist(client, student, fake_llm):
    """① 任务带合法 course_id（标题泛化）-> 先修校验按 ID 判定齐备，确认成功。

    同时验证 U15：任务的 course_id 被解析采信并落库（任务列表可见）。
    """
    draft_id = _prepare(client, student, fake_llm, _generalized_payload())
    fake_llm["extract"].script_json([])            # plan_confirmed 记忆抽取
    r = client.post(f"/api/v1/plans/drafts/{draft_id}/confirm",
                    headers=student["headers"])
    assert r.status_code == 200, r.text

    tasks = client.get("/api/v1/tasks",
                       headers=student["headers"]).json()["data"]["items"]
    assert {t["course_id"] for t in tasks} == {"c_py_01", "c_py_02"}


def test_generalized_title_with_course_id_still_triggers(client, student, fake_llm):
    """② M6 核心回归：泛化标题（不含课程名）但带 course_id -> 先修校验仍触发。

    场景：确认时微调，只保留 course_id=c_py_02 的任务（先修 c_py_01 不在
    计划中）。旧逻辑靠标题匹配会漏校，新逻辑按 ID 必须拦截。
    """
    full = _generalized_payload()
    draft_id = _prepare(client, student, fake_llm, full)

    # 微调：只留进阶阶段（c_py_02），先修 c_py_01 被移除
    broken = dict(full)
    broken["stages"] = [full["stages"][1]]
    r = client.post(f"/api/v1/plans/drafts/{draft_id}/confirm",
                    json={"plan_payload": broken}, headers=student["headers"])
    assert r.status_code == 422, r.text
    assert "先修" in r.json()["message"]


def test_title_fallback_without_course_id(client, student, fake_llm):
    """③ 无 course_id 的旧式数据 -> 标题 substring 降级匹配仍生效。

    场景：确认时微调，只保留标题含「Python 面向对象与进阶」的任务且不带
    course_id（旧数据形态）。降级路径应命中 c_py_02 并拦截缺失的先修。
    """
    p = valid_plan_json()
    draft_id = _prepare(client, student, fake_llm, p)

    # 微调：只留进阶阶段；任务标题保留课程名，不带 course_id 字段
    broken = {"goal": p["goal"], "start_date": p["start_date"],
              "end_date": p["end_date"], "daily_minutes": p["daily_minutes"],
              "stages": [p["stages"][1]]}
    r = client.post(f"/api/v1/plans/drafts/{draft_id}/confirm",
                    json={"plan_payload": broken}, headers=student["headers"])
    assert r.status_code == 422, r.text
    assert "先修" in r.json()["message"]
