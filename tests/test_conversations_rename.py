"""会话改名接口测试（R01：PUT /conversations/{id}/title）。

覆盖点：
1. 改名成功且新标题落库（列表接口可读回）；
2. 安全红线：学生 A 改学生 B 的会话 → 404（越权与不存在同话术，不泄露存在性）；
3. 请求校验：标题超过 50 字 → 422；空串 → 422（DTO Field 约束）。
"""
from __future__ import annotations


def _make_session(client, headers) -> str:
    """以指定学生身份创建一个会话，返回 session_id。"""
    r = client.post("/api/v1/conversations", json={"title": "旧标题"},
                    headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["data"]["session_id"]


def test_rename_success_persists(client, student):
    """改名成功：接口返回 ok，且列表读回的标题为新值（证明落库）。"""
    sid = _make_session(client, student["headers"])
    r = client.put(f"/api/v1/conversations/{sid}/title",
                   json={"title": "循环专项突破"}, headers=student["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["code"] == 0

    # 通过列表接口验证新标题已持久化（旧标题不再出现）
    items = client.get("/api/v1/conversations", headers=student["headers"]) \
        .json()["data"]["items"]
    titles = [c["title"] for c in items if c["session_id"] == sid]
    assert titles == ["循环专项突破"]


def test_rename_cross_student_forbidden(client, student, student_b):
    """越权 404：B 改 A 的会话 → 404 且业务码 2003（不泄露会话是否存在）。"""
    sid = _make_session(client, student["headers"])
    r = client.put(f"/api/v1/conversations/{sid}/title",
                   json={"title": "被我劫持了"}, headers=student_b["headers"])
    assert r.status_code == 404
    assert r.json()["code"] == 2003

    # 归属校验兜底确认：A 的标题未被篡改
    items = client.get("/api/v1/conversations", headers=student["headers"]) \
        .json()["data"]["items"]
    titles = [c["title"] for c in items if c["session_id"] == sid]
    assert titles == ["旧标题"]


def test_rename_too_long_422(client, student):
    """标题超过 50 字 → FastAPI 422（Field max_length=50）。"""
    sid = _make_session(client, student["headers"])
    r = client.put(f"/api/v1/conversations/{sid}/title",
                   json={"title": "超" * 51}, headers=student["headers"])
    assert r.status_code == 422


def test_rename_empty_422(client, student):
    """空串标题 → 422（Field min_length=1，避免把会话改成空名）。"""
    sid = _make_session(client, student["headers"])
    r = client.put(f"/api/v1/conversations/{sid}/title",
                   json={"title": ""}, headers=student["headers"])
    assert r.status_code == 422
