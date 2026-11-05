"""任务与进度接口测试（EDU-FR-014~016 / BR-004 / AT-003 / AT-004）。"""
from __future__ import annotations


def test_task_list_and_filter(client, student, confirmed_plan):
    tasks = confirmed_plan["tasks"]
    assert len(tasks) == 3
    stage = tasks[0]["stage"]
    r = client.get("/api/v1/tasks", params={"stage": stage},
                   headers=student["headers"])
    got = r.json()["data"]["items"]
    assert got and all(t["stage"] == stage for t in got)


def test_mark_done_recomputes_rate(client, student, confirmed_plan):
    """EDU-AT-004 / BR-004：完成率由程序按数据库重新计算。"""
    tasks = confirmed_plan["tasks"]
    tid = tasks[0]["task_id"]

    before = client.get("/api/v1/tasks/progress",
                        headers=student["headers"]).json()["data"]["overall"]
    assert before["completion_rate"] == 0.0

    r = client.patch(f"/api/v1/tasks/{tid}/status",
                     json={"status": "done"}, headers=student["headers"])
    assert r.status_code == 200

    after = client.get("/api/v1/tasks/progress",
                       headers=student["headers"]).json()["data"]["overall"]
    assert after["done"] == 1
    assert abs(after["completion_rate"] - 1 / 3) < 1e-3   # 接口保留 4 位小数
    assert after["completion_percent"] == "33.3%"


def test_task_completion_sets_completed_at(client, student, confirmed_plan):
    tid = confirmed_plan["tasks"][0]["task_id"]
    client.patch(f"/api/v1/tasks/{tid}/status", json={"status": "done"},
                 headers=student["headers"])
    r = client.get("/api/v1/tasks", params={"status": "done"},
                   headers=student["headers"])
    items = r.json()["data"]["items"]
    assert items and items[0]["completed_at"]


def test_defer_keeps_original_status(client, student, confirmed_plan):
    """FR-016：延后要保留原始状态。"""
    tid = confirmed_plan["tasks"][1]["task_id"]
    client.patch(f"/api/v1/tasks/{tid}/status", json={"status": "in_progress"},
                 headers=student["headers"])
    r = client.post(f"/api/v1/tasks/{tid}/defer",
                    json={"reason": "这周有事", "new_due_date": "2027-03-01"},
                    headers=student["headers"])
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["status"] == "deferred"
    assert d["original_status"] == "in_progress"
    assert d["new_due_date"] == "2027-03-01"


def test_task_isolation(client, student, student_b, confirmed_plan):
    """BR-005：B 学生改不了 A 的任务。"""
    tid = confirmed_plan["tasks"][0]["task_id"]
    r = client.patch(f"/api/v1/tasks/{tid}/status",
                     json={"status": "done"}, headers=student_b["headers"])
    assert r.status_code in (403, 404)


def test_invalid_status_rejected(client, student, confirmed_plan):
    tid = confirmed_plan["tasks"][0]["task_id"]
    r = client.patch(f"/api/v1/tasks/{tid}/status",
                     json={"status": "finished"}, headers=student["headers"])
    assert r.status_code == 422
