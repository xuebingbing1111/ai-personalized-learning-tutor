"""长期记忆接口测试（EDU-FR-018~022 / AT-006 / AT-012 / BR-013）。"""
from __future__ import annotations


def _upsert(client, student, key, content, mtype="weakness"):
    r = client.post("/api/v1/memory",
                    json={"memory_type": mtype, "memory_key": key,
                          "content": content},
                    headers=student["headers"])
    assert r.status_code == 200, r.text
    return r.json()["data"]


def test_manual_upsert_and_list(client, student):
    _upsert(client, student, "薄弱点", "循环嵌套容易绕晕")
    r = client.get("/api/v1/memory", headers=student["headers"])
    items = r.json()["data"]["items"]
    assert any(i["content"] == "循环嵌套容易绕晕" for i in items)


def test_keyword_search_hits(client, student):
    """EDU-AT-006 / FR-041：关键词检索命中。"""
    _upsert(client, student, "薄弱点", "列表推导式看不懂")
    r = client.post("/api/v1/memory/search", json={"query": "推导式"},
                    headers=student["headers"])
    items = r.json()["data"]["items"]
    assert items and items[0]["content"] == "列表推导式看不懂"


def test_semantic_search_hits(client, student):
    """FR-041 语义侧：查询词与记忆不完全相同也应命中（本地哈希向量）。"""
    _upsert(client, student, "薄弱点", "Python 的装饰器语法总是记不住")
    r = client.post("/api/v1/memory/search", json={"query": "我哪里薄弱，装饰器学不会"},
                    headers=student["headers"])
    items = r.json()["data"]["items"]
    assert items, "语义检索应命中装饰器相关记忆"


def test_memory_persisted_in_sqlite(client, student):
    """EDU-AT-012：记忆落 SQLite（不是进程内存）——换一个新连接仍可查。"""
    _upsert(client, student, "职业目标", "想成为数据分析师")
    from db.orm import SessionLocal
    from memory.retriever import hybrid_search
    with SessionLocal() as db:
        hits = hybrid_search(db, student["id"], "数据分析师", top_k=3)
    assert hits and hits[0].content == "想成为数据分析师"


def test_memory_events_logged(client, student):
    """FR-040：记忆变更留痕。"""
    d = _upsert(client, student, "偏好", "喜欢做练习题巩固")
    r = client.get(f"/api/v1/memory/{d['memory_id']}/events",
                   headers=student["headers"])
    events = r.json()["data"]["items"]
    assert events and events[0]["action"] == "create"


def test_upsert_same_key_updates(client, student):
    d1 = _upsert(client, student, "薄弱点", "旧的薄弱点描述")
    _upsert(client, student, "薄弱点", "新的薄弱点描述")
    r = client.get("/api/v1/memory", headers=student["headers"])
    items = [i for i in r.json()["data"]["items"]
             if i["memory_key"] == "薄弱点"]
    assert len(items) == 1                      # 按 (type, key) 去重
    assert items[0]["content"] == "新的薄弱点描述"
    assert items[0]["memory_id"] == d1["memory_id"]


def test_memory_isolated(client, student, student_b):
    """BR-005/012：B 搜不到 A 的记忆。"""
    _upsert(client, student, "秘密", "只有A能看到的记忆内容XYZ")
    r = client.post("/api/v1/memory/search", json={"query": "XYZ"},
                    headers=student_b["headers"])
    assert r.json()["data"]["total"] == 0
    r = client.delete("/api/v1/memory/whatever999",
                      headers=student_b["headers"])
    assert r.status_code == 404


def test_memory_extracted_from_requirement(client, student, fake_llm):
    """需求保存 -> 记忆抽取（触发点 1）+ 协调（reconcile）全链路。"""
    fake_llm["extract"].script_json([
        {"memory_type": "goal", "memory_key": "学习目标",
         "content": "三个月学会 Python 基础", "confidence": 0.9},
    ])
    fake_llm["reconcile"].script_json(
        {"action": "create", "reason": "新目标", "merged_content": None})
    from tests.conftest import _days_from_today
    r = client.post("/api/v1/requirements",
                    json={"learning_goal": "三个月学会 Python 基础",
                          "current_level": "零基础",
                          "target_date": _days_from_today(90),
                          "daily_minutes": 60, "weak_topics": []},
                    headers=student["headers"])
    assert r.status_code == 200
    updates = r.json()["data"]["memory_updates"]
    assert updates and updates[0]["action"] == "create"
    assert updates[0]["key"] == "学习目标"

    r = client.post("/api/v1/memory/search", json={"query": "Python 目标"},
                    headers=student["headers"])
    assert r.json()["data"]["total"] >= 1
