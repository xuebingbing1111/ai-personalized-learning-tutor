"""U22/L7 回归测试：DTO 声明字段真正生效——ChatIn.session_id 与 MemorySearchIn.memory_type。

验证行为（缺陷 L7 + 安全红线）：
- 旧实现 ChatIn.session_id / MemorySearchIn.memory_type 声明了但被忽略；
- 修复后：
  ① chat 请求体带自己的 session_id -> 消息进入该会话（body 优先于路径）；
  ② chat 请求体带【他人】的 session_id -> 拒绝（403/404），不落任何消息
     —— 越权红线：session_id 必须先做归属校验才可信；
  ③ memory/search 带 memory_type -> 检索结果按类型过滤（在已带
     student_id 过滤的学生子集内叠加，不破坏隔离）。
"""
from __future__ import annotations


def _make_session(client, headers) -> str:
    r = client.post("/api/v1/conversations", json={"title": "t"},
                    headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["data"]["session_id"]


def test_chat_with_own_session_id_routes_message(client, student, fake_llm):
    """① body 带自己的另一个 session_id -> 消息进入该会话，路径会话不受影响。"""
    path_sid = _make_session(client, student["headers"])
    target_sid = _make_session(client, student["headers"])

    fake_llm["chat"].script("好的，已了解。")
    fake_llm["extract"].script_json([])            # chat_turn 记忆抽取：无候选
    r = client.post(f"/api/v1/conversations/{path_sid}/chat",
                    json={"message": "记住我喜欢的颜色",
                          "session_id": target_sid},
                    headers=student["headers"])
    assert r.status_code == 200, r.text
    # 响应回显的会话应为 body 指定的目标会话
    assert r.json()["data"]["session_id"] == target_sid

    msgs = client.get(f"/api/v1/conversations/{target_sid}/messages",
                      headers=student["headers"]).json()["data"]["items"]
    assert any(m["role"] == "user" and m["content"] == "记住我喜欢的颜色"
               for m in msgs)
    # 路径会话不应被写入任何消息
    path_msgs = client.get(f"/api/v1/conversations/{path_sid}/messages",
                           headers=student["headers"]).json()["data"]["items"]
    assert path_msgs == []


def test_chat_rejects_foreign_session_id(client, student, student_b):
    """② 越权红线：body.session_id 指向他人会话 -> 拒绝且不写任何消息。"""
    own_sid = _make_session(client, student["headers"])
    foreign_sid = _make_session(client, student_b["headers"])

    r = client.post(f"/api/v1/conversations/{own_sid}/chat",
                    json={"message": "越权尝试写入他人会话",
                          "session_id": foreign_sid},
                    headers=student["headers"])
    assert r.status_code in (403, 404), r.text

    # 他人会话没有被写入消息（归属校验先于任何写库动作）
    msgs = client.get(f"/api/v1/conversations/{foreign_sid}/messages",
                      headers=student_b["headers"]).json()["data"]["items"]
    assert msgs == []


def test_memory_search_filters_by_type(client, student):
    """③ memory_type 过滤生效：类型不匹配的记忆不返回（学生子集内过滤）。"""
    from db.orm import SessionLocal
    from db.repositories import MemoryRepo
    with SessionLocal() as db:
        MemoryRepo.upsert(db, student_id=student["id"], memory_type="goal",
                          memory_key="goal_python", content="目标是学会 Python")
        MemoryRepo.upsert(db, student_id=student["id"], memory_type="weakness",
                          memory_key="weak_loop", content="循环掌握不牢")

    r = client.post("/api/v1/memory/search",
                    json={"query": "循环", "memory_type": "weakness", "top_k": 5},
                    headers=student["headers"])
    assert r.status_code == 200, r.text
    items = r.json()["data"]["items"]
    # 弱项记忆能被检索到（关键词命中），且返回结果全部是 weakness 类型
    assert items, "匹配类型的记忆应能被检索到"
    assert all(m["memory_type"] == "weakness" for m in items)
    # 类型不匹配的 goal 记忆绝不出现
    assert all(m["memory_key"] != "goal_python" for m in items)


def test_memory_search_without_type_returns_all(client, student):
    """不带 memory_type 时行为不变（向后兼容，检索全部类型）。"""
    from db.orm import SessionLocal
    from db.repositories import MemoryRepo
    with SessionLocal() as db:
        MemoryRepo.upsert(db, student_id=student["id"], memory_type="goal",
                          memory_key="goal_python", content="目标是学会 Python")

    r = client.post("/api/v1/memory/search",
                    json={"query": "Python", "top_k": 5},
                    headers=student["headers"])
    assert r.status_code == 200, r.text
    items = r.json()["data"]["items"]
    assert any(m["memory_key"] == "goal_python" for m in items)
