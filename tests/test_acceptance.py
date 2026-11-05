"""13 条 SRS 验收标准（EDU-AT-001~013）落地为可执行测试。

映射关系与教程 docs/AI个性化学习规划与辅导系统-开发清单与实战教程.md 第 12 部分一致。
"""
from __future__ import annotations

import json

from tests.conftest import _days_from_today, valid_plan_json


# ------------------------------------------------------------------ AT-001
def test_at_001_missing_daily_minutes_asks_instead_of_plan(client, student, fake_llm):
    """学生未提供每日学习时长 -> 系统询问补充，不直接生成最终计划。"""
    fake_llm["extract"].script_json({
        "learning_goal": "学 Python", "current_level": "零基础",
        "target_date": "2027-06-30", "daily_minutes": None,
    })
    r = client.post("/api/v1/requirements/parse",
                    json={"text": "我想学Python，零基础，6月底前"},
                    headers=student["headers"])
    d = r.json()["data"]
    assert "daily_minutes" in d["missing_fields"]
    assert "每天" in d["follow_up_question"]
    # 系统不应该直接给出最终计划（生成接口必须先有完整需求）
    fake_llm["plan"].script_json(valid_plan_json())
    r = client.post("/api/v1/plans/generate", headers=student["headers"])
    assert r.status_code == 422        # 需求未保存，拒绝生成


# ------------------------------------------------------------------ AT-002
def test_at_002_complete_requirement_yields_structured_plan(client, student,
                                                            fake_llm):
    """完整学习需求 -> 符合规定字段的结构化计划。"""
    fake_llm["extract"].script_json([])
    r = client.post("/api/v1/requirements",
                    json={"learning_goal": "三个月掌握 Python 基础",
                          "current_level": "零基础",
                          "target_date": _days_from_today(90),
                          "daily_minutes": 120, "weak_topics": ["循环"]},
                    headers=student["headers"])
    assert r.status_code == 200
    fake_llm["plan"].script_json(valid_plan_json())
    r = client.post("/api/v1/plans/generate", headers=student["headers"])
    assert r.status_code == 200
    plan = r.json()["data"]["plan"]
    for field in ("goal", "start_date", "end_date", "daily_minutes", "stages"):
        assert field in plan
    stage = plan["stages"][0]
    for field in ("stage_name", "start_date", "end_date", "tasks"):
        assert field in stage
    task = stage["tasks"][0]
    for field in ("title", "due_date", "planned_minutes", "stage",
                  "completion_criteria"):
        assert field in task


# ------------------------------------------------------------------ AT-003
def test_at_003_today_tasks_from_database(client, student, confirmed_plan):
    """学生查询当天任务 -> 返回数据库中实际保存的任务。"""
    tasks = confirmed_plan["tasks"]
    day = tasks[0]["due_date"]
    r = client.get("/api/v1/tasks", params={"day": day},
                   headers=student["headers"])
    items = r.json()["data"]["items"]
    assert items and items[0]["task_id"] == tasks[0]["task_id"]


# ------------------------------------------------------------------ AT-004
def test_at_004_completion_rate_recomputed(client, student, confirmed_plan):
    """任务标记完成 -> 状态保存 + 完成率重新计算。"""
    tids = [t["task_id"] for t in confirmed_plan["tasks"]]
    for tid in tids:
        r = client.patch(f"/api/v1/tasks/{tid}/status",
                         json={"status": "done"}, headers=student["headers"])
        assert r.status_code == 200
    d = client.get("/api/v1/tasks/progress",
                   headers=student["headers"]).json()["data"]["overall"]
    assert d["completion_rate"] == 1.0
    assert d["completion_percent"] == "100.0%"


# ------------------------------------------------------------------ AT-005
def test_at_005_second_day_continues_with_history(client, student, fake_llm):
    """第二天继续对话 -> 系统能利用对应会话历史。"""
    sid = client.post("/api/v1/conversations", json={"title": "第二天"},
                      headers=student["headers"]).json()["data"]["session_id"]
    fake_llm["chat"].script("记住你的名字了", "你昨天说过你叫小明")
    fake_llm["extract"].script_json([], [])
    client.post(f"/api/v1/conversations/{sid}/chat",
                json={"message": "我叫小明"}, headers=student["headers"])
    client.post(f"/api/v1/conversations/{sid}/chat",
                json={"message": "我叫什么？"}, headers=student["headers"])
    msgs = client.get(f"/api/v1/conversations/{sid}/messages",
                      headers=student["headers"]).json()["data"]["items"]
    assert len(msgs) == 4
    # 第二轮提示词里带着第一轮历史
    flat = json.dumps([str(m) for m in fake_llm["chat"].calls[1]],
                      ensure_ascii=False)
    assert "小明" in flat


# ------------------------------------------------------------------ AT-006
def test_at_006_weakness_question_hits_long_term_memory(client, student,
                                                        fake_llm):
    """学生询问薄弱项 -> 检索并使用相关长期记忆。"""
    client.post("/api/v1/memory",
                json={"memory_type": "weakness", "memory_key": "薄弱点",
                      "content": "Python 闭包和装饰器容易混淆"},
                headers=student["headers"])
    # 对话上下文中的记忆块应包含这条记忆
    from memory.retriever import build_context_block
    from db.orm import SessionLocal
    with SessionLocal() as db:
        block = build_context_block(db, student["id"], "我哪里薄弱？")
    assert "装饰器" in block


# ------------------------------------------------------------------ AT-007
def test_at_007_goal_change_updates_memory(client, student, fake_llm):
    """修改学习目标 -> 新目标生效，长期记忆协调更新。"""
    fake_llm["extract"].script_json(
        [{"memory_type": "goal", "memory_key": "学习目标",
          "content": "学会 Python 基础", "confidence": 0.9}])
    fake_llm["reconcile"].script_json(
        {"action": "create", "reason": "初始目标", "merged_content": None})
    client.post("/api/v1/requirements",
                json={"learning_goal": "学会 Python 基础",
                      "current_level": "零基础",
                      "target_date": _days_from_today(90),
                      "daily_minutes": 60, "weak_topics": []},
                headers=student["headers"])

    # 改目标 -> 第二次抽取 + 协调应判定为 update
    fake_llm["extract"].script_json(
        [{"memory_type": "goal", "memory_key": "学习目标",
          "content": "转行做数据分析", "confidence": 0.95}])
    fake_llm["reconcile"].script_json(
        {"action": "update", "reason": "目标变更，以新目标为准",
         "merged_content": "学习目标已从 Python 基础调整为转行做数据分析"})
    client.patch("/api/v1/requirements/current",
                 json={"learning_goal": "转行做数据分析"},
                 headers=student["headers"])
    # 手动触发一次需求保存事件（patch 不走记忆，按实现走 save）
    fake_llm["extract"].script_json(
        [{"memory_type": "goal", "memory_key": "学习目标",
          "content": "转行做数据分析", "confidence": 0.95}])
    fake_llm["reconcile"].script_json(
        {"action": "update", "reason": "目标变更，以新目标为准",
         "merged_content": "学习目标：转行做数据分析"})
    client.post("/api/v1/requirements",
                json={"learning_goal": "转行做数据分析",
                      "current_level": "零基础",
                      "target_date": _days_from_today(90),
                      "daily_minutes": 60, "weak_topics": []},
                headers=student["headers"])

    items = client.get("/api/v1/memory", headers=student["headers"]) \
        .json()["data"]["items"]
    goals = [i for i in items if i["memory_key"] == "学习目标"]
    assert len(goals) == 1
    assert "数据分析" in goals[0]["content"]


# ------------------------------------------------------------------ AT-008
def test_at_008_cross_student_access_denied(client, student, student_b):
    """学生尝试访问其他学生资料 -> 拒绝。"""
    r = client.get(f"/api/v1/students/{student['id']}/overview",
                   headers=student_b["headers"])
    assert r.status_code == 403
    r = client.get(f"/api/v1/students/{student['id']}/overview",
                   headers=student["headers"])
    assert r.status_code == 200


# ------------------------------------------------------------------ AT-009
def test_at_009_bad_model_output_no_data_write(client, student, fake_llm):
    """模型输出非预期结构 -> 拒绝并重试/兜底，不写业务数据。"""
    fake_llm["extract"].script("not json at all", "still not {json")
    r = client.post("/api/v1/requirements/parse", json={"text": "xx"},
                    headers=student["headers"])
    assert r.json()["data"]["degraded"] is True
    # 需求表没有写入任何东西
    r = client.get("/api/v1/requirements/current", headers=student["headers"])
    assert r.json()["data"] is None


# ------------------------------------------------------------------ AT-010
def test_at_010_tool_failure_explicit(client, student):
    """工具调用失败 -> 明确错误提示，不伪装为成功。"""
    from tools.registry import dispatch
    obs = json.loads(dispatch("get_course_catalog", {"keyword": "量子力学"},
                              student["id"]))
    assert obs["success"] is False
    assert obs.get("error", {}).get("code") == "NOT_FOUND"


# ------------------------------------------------------------------ AT-011
def test_at_011_history_truncated_but_continuous(client, student, fake_llm):
    """会话历史超长 -> 裁剪后仍能连续回答（limit=12 的历史块）。"""
    sid = client.post("/api/v1/conversations", json={"title": "长会话"},
                      headers=student["headers"]).json()["data"]["session_id"]
    # 只脚本最后一轮：前面轮次全部走"未脚本化"占位回答
    fake_llm["extract"].script_json(*([[]] * 20))
    for i in range(20):
        r = client.post(f"/api/v1/conversations/{sid}/chat",
                        json={"message": f"第{i}轮问题"},
                        headers=student["headers"])
        assert r.status_code == 200
    fake_llm["chat"].script("最后一轮仍能正常回答")
    r = client.post(f"/api/v1/conversations/{sid}/chat",
                    json={"message": "还能回答吗？"},
                    headers=student["headers"])
    assert r.status_code == 200
    assert r.json()["data"]["answer"] == "最后一轮仍能正常回答"
    # 历史块不超过 12 条 -> 提示词中不会出现第 0 轮的原文
    last_call = fake_llm["chat"].calls[-1]
    flat = json.dumps([str(m) for m in last_call], ensure_ascii=False)
    assert "第0轮问题" not in flat


# ------------------------------------------------------------------ AT-012
def test_at_012_memory_survives_restart(client, student):
    """系统重启后查询长期记忆 -> 仍可检索（SQLite 持久化）。"""
    client.post("/api/v1/memory",
                json={"memory_type": "preference", "memory_key": "学习偏好",
                      "content": "偏好晚上学习，喜欢看图解"},
                headers=student["headers"])
    # 模拟"重启"：直接开新数据库会话检索（engine 是全局的，
    # SQLite 文件在磁盘上，新会话等价于重启后的进程）
    from db.orm import SessionLocal
    from memory.retriever import hybrid_search
    with SessionLocal() as db:
        hits = hybrid_search(db, student["id"], "什么时候学习", top_k=5)
    assert hits and hits[0].content == "偏好晚上学习，喜欢看图解"


# ------------------------------------------------------------------ AT-013
def test_at_013_conflicting_goal_updates_with_trace(client, student, fake_llm):
    """新目标与旧记忆冲突 -> 按规则更新并留痕（old_content 保留）。"""
    # 第一次：写入旧目标
    fake_llm["extract"].script_json(
        [{"memory_type": "goal", "memory_key": "学习目标",
          "content": "学会 Web 开发", "confidence": 0.9}])
    fake_llm["reconcile"].script_json(
        {"action": "create", "reason": "新记忆", "merged_content": None})
    client.post("/api/v1/requirements",
                json={"learning_goal": "学会 Web 开发", "current_level": "零基础",
                      "target_date": _days_from_today(90),
                      "daily_minutes": 60, "weak_topics": []},
                headers=student["headers"])
    old = client.get("/api/v1/memory", headers=student["headers"]) \
        .json()["data"]["items"]
    mem_id = [i for i in old if i["memory_key"] == "学习目标"][0]["memory_id"]

    # 第二次：目标冲突，协调判 update + merged_content
    fake_llm["extract"].script_json(
        [{"memory_type": "goal", "memory_key": "学习目标",
          "content": "转向数据分析方向", "confidence": 0.95}])
    fake_llm["reconcile"].script_json(
        {"action": "update", "reason": "用户明确表达新目标，旧目标被替代",
         "merged_content": "学习目标：数据分析方向（原 Web 开发）"})
    client.post("/api/v1/requirements",
                json={"learning_goal": "转向数据分析方向",
                      "current_level": "零基础",
                      "target_date": _days_from_today(90),
                      "daily_minutes": 60, "weak_topics": []},
                headers=student["headers"])

    events = client.get(f"/api/v1/memory/{mem_id}/events",
                        headers=student["headers"]).json()["data"]["items"]
    actions = [e["action"] for e in events]
    assert "update" in actions                       # 留痕
    upd = next(e for e in events if e["action"] == "update")
    assert "Web 开发" in (upd["old_content"] or "")  # 旧目标未丢失
    assert "数据分析" in upd["new_content"]
