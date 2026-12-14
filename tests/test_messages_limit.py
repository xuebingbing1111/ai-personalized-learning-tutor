"""U19/L2 回归测试：消息读取 limit 参数（默认 100、上限 500、只返回最新）。

验证行为（缺陷 L2）：
- 旧实现消息读取无 limit，长会话全量返回；
- 修复后：GET /conversations/{sid}/messages 支持 limit 查询参数
  （默认 100，上限 500），超出的历史只返回最新的 limit 条；
- 同时删除 services/conversation_service.py 与 API 层的重复实现
  （该模块无任何代码引用，仅教程文档提及 -> 直接删除，API 层为唯一实现）。
"""
from __future__ import annotations


def _make_session(client, headers) -> str:
    r = client.post("/api/v1/conversations", json={"title": "limit测试"},
                    headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["data"]["session_id"]


def test_limit_returns_latest_messages(client, student, fake_llm):
    """超过 limit 的会话只返回 limit 条，且为最新的消息。"""
    sid = _make_session(client, student["headers"])
    fake_llm["chat"].script(*[f"回答{i}" for i in range(5)])
    fake_llm["extract"].script_json(*[[] for _ in range(5)])
    for i in range(5):
        r = client.post(f"/api/v1/conversations/{sid}/chat",
                        json={"message": f"问题{i}"}, headers=student["headers"])
        assert r.status_code == 200, r.text

    r = client.get(f"/api/v1/conversations/{sid}/messages?limit=2",
                   headers=student["headers"])
    assert r.status_code == 200
    items = r.json()["data"]["items"]
    assert len(items) == 2
    # 只返回最新一轮：问题4 + 回答4（按时间升序）
    assert items[0]["content"] == "问题4"
    assert items[-1]["content"] == "回答4"


def test_default_limit_is_100(client, student):
    """无参数默认 100：批量写 120 条消息，只返回最新 100 条。"""
    sid = _make_session(client, student["headers"])
    from db.orm import SessionLocal
    from db.repositories import MessageRepo
    with SessionLocal() as db:
        for i in range(120):
            MessageRepo.add(db, sid, "user", f"m{i:03d}")

    r = client.get(f"/api/v1/conversations/{sid}/messages",
                   headers=student["headers"])
    assert r.status_code == 200
    items = r.json()["data"]["items"]
    assert len(items) == 100
    assert items[-1]["content"] == "m119"      # 最新一条
    assert items[0]["content"] == "m020"       # 第 21 条起（最早的 20 条被截掉）


def test_limit_capped_at_500(client, student):
    """limit 超过上限 500 -> 参数校验拒绝（422），防止恶意拉全量。"""
    sid = _make_session(client, student["headers"])
    r = client.get(f"/api/v1/conversations/{sid}/messages?limit=1000",
                   headers=student["headers"])
    assert r.status_code == 422


def test_conversation_service_module_removed():
    """重复实现已删除：services.conversation_service 不再存在。

    取舍说明：该模块无任何代码引用（仅教程文档提及），API 层为唯一实现。
    """
    import importlib
    try:
        importlib.import_module("services.conversation_service")
    except ModuleNotFoundError:
        return
    raise AssertionError("services/conversation_service.py 应已被删除（U19）")
