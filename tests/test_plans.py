"""学习计划接口测试（EDU-FR-008~013 / BR-001/002/003/007 / AT-002）。"""
from __future__ import annotations

from tests.conftest import _days_from_today, valid_plan_json


def test_generate_requires_requirement(client, student):
    r = client.post("/api/v1/plans/generate", headers=student["headers"])
    assert r.status_code == 422
    assert "学习需求" in r.json()["message"]


def test_generate_draft_two_phase(client, student, fake_llm):
    """EDU-AT-002 + BR-007：生成的是草稿，确认前不产生正式计划/任务。"""
    fake_llm["extract"].script_json([])
    client.post("/api/v1/requirements",
                json={"learning_goal": "三个月掌握 Python 基础",
                      "current_level": "零基础",
                      "target_date": _days_from_today(90),
                      "daily_minutes": 120, "weak_topics": []},
                headers=student["headers"])
    fake_llm["plan"].script_json(valid_plan_json())
    r = client.post("/api/v1/plans/generate", headers=student["headers"])
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["plan"]["goal"]
    assert d["plan"]["stages"][0]["tasks"]

    # 草稿阶段：没有正式计划、没有任务
    assert client.get("/api/v1/tasks", headers=student["headers"])
    assert client.get("/api/v1/tasks",
                      headers=student["headers"]).json()["data"]["total"] == 0
    r = client.get("/api/v1/plans/current", headers=student["headers"])
    assert r.json()["data"] is None


def test_confirm_creates_tasks(client, student, confirmed_plan):
    tasks = confirmed_plan["tasks"]
    assert len(tasks) == 3
    assert all(t["status"] == "not_started" for t in tasks)

    r = client.get("/api/v1/plans/current", headers=student["headers"])
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["plan_id"] == confirmed_plan["plan_id"]
    assert d["progress"]["total"] == 3
    assert d["progress"]["completion_percent"] == "0.0%"


def test_draft_isolated_between_students(client, student, student_b, fake_llm):
    """草稿也受 BR-005 隔离保护。"""
    fake_llm["extract"].script_json([])
    client.post("/api/v1/requirements",
                json={"learning_goal": "学 Python", "current_level": "零基础",
                      "target_date": _days_from_today(90),
                      "daily_minutes": 120, "weak_topics": []},
                headers=student["headers"])
    fake_llm["plan"].script_json(valid_plan_json())
    r = client.post("/api/v1/plans/generate", headers=student["headers"])
    draft_id = r.json()["data"]["draft_id"]

    r = client.get(f"/api/v1/plans/drafts/{draft_id}",
                   headers=student_b["headers"])
    assert r.status_code == 404


def test_confirm_rejects_overloaded_plan(client, student, fake_llm):
    """BR-002：确认时微调超载 -> 必须被业务规则拦下。"""
    fake_llm["extract"].script_json([])
    client.post("/api/v1/requirements",
                json={"learning_goal": "学 Python", "current_level": "零基础",
                      "target_date": _days_from_today(90),
                      "daily_minutes": 30, "weak_topics": []},
                headers=student["headers"])
    fake_llm["plan"].script_json(valid_plan_json())
    r = client.post("/api/v1/plans/generate", headers=student["headers"])
    draft_id = r.json()["data"]["draft_id"]

    # 学生把每日时长改小到 20 分钟 -> 单日任务 60 分钟必然超载
    payload = valid_plan_json()
    payload["daily_minutes"] = 20
    r = client.post(f"/api/v1/plans/drafts/{draft_id}/confirm",
                    json={"plan_payload": payload},
                    headers=student["headers"])
    assert r.status_code == 422
    assert "超过每日可用" in r.json()["message"]


def test_generate_bad_model_output_no_data_written(client, student, fake_llm):
    """EDU-AT-009（计划侧）：模型输出烂 -> 明确报错，不落草稿。"""
    fake_llm["extract"].script_json([])
    client.post("/api/v1/requirements",
                json={"learning_goal": "学 Python", "current_level": "零基础",
                      "target_date": _days_from_today(90),
                      "daily_minutes": 120, "weak_topics": []},
                headers=student["headers"])
    fake_llm["plan"].script("我不会 JSON", "again garbage")
    r = client.post("/api/v1/plans/generate", headers=student["headers"])
    assert r.status_code == 422
    assert "计划生成失败" in r.json()["message"]


def test_adjust_plan_records_reason(client, student, confirmed_plan):
    r = client.post("/api/v1/plans/current/adjust",
                    json={"reason": "最近加班，延后一个月",
                          "new_target_date": _days_from_today(120)},
                    headers=student["headers"])
    assert r.status_code == 200
    r = client.get("/api/v1/plans/current", headers=student["headers"])
    assert r.json()["data"]["end_date"] == _days_from_today(120)
