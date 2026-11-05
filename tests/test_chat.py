"""对话链与会话接口测试（EDU-FR-025~031 / AT-005 / AT-010 / BR-005）。"""
from __future__ import annotations

import json


def _make_session(client, headers) -> str:
    r = client.post("/api/v1/conversations", json={"title": "测试会话"},
                    headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["data"]["session_id"]


def test_chat_plain_answer(client, student, fake_llm):
    sid = _make_session(client, student["headers"])
    fake_llm["chat"].script("循环的学习建议是先掌握 for 再学 while。")
    fake_llm["extract"].script_json([])          # chat_turn 记忆抽取：无候选
    r = client.post(f"/api/v1/conversations/{sid}/chat",
                    json={"message": "循环怎么学？"},
                    headers=student["headers"])
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert "循环" in d["answer"]
    assert d["tool_calls"] == []
    assert d["elapsed_ms"] >= 0


def test_chat_with_tool_call_round(client, student, confirmed_plan, fake_llm):
    """模型先调 get_learning_progress 工具再作答：工具轮 + 最终回答。"""
    sid = _make_session(client, student["headers"])
    fake_llm["chat"].script_tool_calls(
        [{"name": "get_learning_progress",
          "args": {"student_id": "stu_attacker"},    # 越权注入会被强制覆盖
          "id": "call_1"}],
    ).script("你目前的完成率是 0%，建议从基础阶段开始。")
    fake_llm["extract"].script_json([])
    r = client.post(f"/api/v1/conversations/{sid}/chat",
                    json={"message": "我的学习进度怎么样？"},
                    headers=student["headers"])
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["tool_calls"] and d["tool_calls"][0]["tool"] == "get_learning_progress"
    assert "完成率" in d["answer"]


def test_chat_history_persisted(client, student, fake_llm):
    """EDU-AT-005：会话历史落库，下一轮可续（短期记忆）。"""
    sid = _make_session(client, student["headers"])
    fake_llm["chat"].script("第一轮回答", "第二轮回答")
    fake_llm["extract"].script_json([], [])
    for msg in ("你好", "接着说"):
        r = client.post(f"/api/v1/conversations/{sid}/chat",
                        json={"message": msg}, headers=student["headers"])
        assert r.status_code == 200

    r = client.get(f"/api/v1/conversations/{sid}/messages",
                   headers=student["headers"])
    msgs = r.json()["data"]["items"]
    roles = [m["role"] for m in msgs]
    assert roles == ["user", "assistant", "user", "assistant"]
    contents = " ".join(m["content"] for m in msgs)
    assert "第一轮回答" in contents and "第二轮回答" in contents


def test_conversation_isolated(client, student, student_b):
    """BR-005：B 看不到 A 的会话。"""
    sid = _make_session(client, student["headers"])
    r = client.get(f"/api/v1/conversations/{sid}/messages",
                   headers=student_b["headers"])
    assert r.status_code == 404
    r = client.post(f"/api/v1/conversations/{sid}/chat",
                    json={"message": "hi"}, headers=student_b["headers"])
    assert r.status_code == 404


def test_chat_tool_failure_not_faked(client, student, fake_llm):
    """EDU-AT-010：工具失败返回明确错误，不伪装成功。"""
    from tools.registry import dispatch
    obs = dispatch("get_learning_progress", {"student_id": student["id"]},
                   student["id"])
    assert '"success": false' in obs or '"success":false' in obs

    # 未知工具
    obs2 = dispatch("no_such_tool", {}, student["id"])
    o2 = json.loads(obs2)
    assert o2["success"] is False


def test_dispatch_overrides_student_id(client, student):
    """BR-005 核心防线：模型传来的 student_id 一律被后端覆盖。"""
    from tools.registry import dispatch
    import json
    obs = json.loads(dispatch("get_student_profile",
                              {"student_id": "stu_evil"}, student["id"]))
    # 观察文本是 ToolResult.to_observation() 的 JSON 字符串
    assert obs["success"] is True
    assert "stu_evil" not in json.dumps(obs, ensure_ascii=False)


def test_chat_messages_use_history_context(client, student, fake_llm):
    """历史块进入第二轮提示词（prepare_context 读取短期记忆）。"""
    sid = _make_session(client, student["headers"])
    fake_llm["chat"].script("答1", "答2")
    fake_llm["extract"].script_json([], [])
    client.post(f"/api/v1/conversations/{sid}/chat",
                json={"message": "我叫小明"}, headers=student["headers"])
    client.post(f"/api/v1/conversations/{sid}/chat",
                json={"message": "我叫什么？"}, headers=student["headers"])
    # 第二轮调用的消息里应包含第一轮的问答
    second_call = fake_llm["chat"].calls[1]
    flat = json.dumps([m if isinstance(m, str) else str(m)
                       for m in second_call], ensure_ascii=False)
    assert "我叫小明" in flat or "小明" in flat
