"""U10：chat 单会话单事务与异常回滚测试（缺陷 M7）。

验证的行为：
1. LLM 抛异常 → 整体回滚，消息表不得留下该轮的用户消息（不留孤立消息），
   接口返回统一错误信封（code != 0）；
2. 正常对话 → 用户消息和助手消息都落库（正常路径回归）。
"""
from __future__ import annotations


class _BoomModel:
    """invoke 必抛异常的假模型：模拟 LLM 宕机（区别于返回错误文本）。"""

    def bind_tools(self, tools=None, **kwargs):          # noqa: ARG002
        return self

    def invoke(self, messages, config=None, **kwargs):   # noqa: ARG002
        raise RuntimeError("模拟 LLM 宕机")


def _make_session(client, headers) -> str:
    r = client.post("/api/v1/conversations", json={"title": "回滚测试"},
                    headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["data"]["session_id"]


def test_llm_failure_rolls_back_user_message(client, student, fake_llm, monkeypatch):
    """用例1：LLM 抛异常 → 该轮用户消息被回滚，不留孤立消息。"""
    import chains.chat_chain as chat_mod
    # 用抛异常的假模型替换 chat 链的模型工厂（在 fake_llm 之后覆盖生效）
    monkeypatch.setattr(chat_mod, "get_model",
                        lambda purpose="default", **kw: _BoomModel())

    sid = _make_session(client, student["headers"])
    r = client.post(f"/api/v1/conversations/{sid}/chat",
                    json={"message": "这条用户消息不应落库"},
                    headers=student["headers"])
    # 统一错误信封：HTTP >= 500，code != 0，data 为空
    assert r.status_code >= 500, r.text
    body = r.json()
    assert body["code"] != 0 and body["data"] is None

    # 回滚生效：会话内不应有任何消息（该轮的用户消息未落库）
    r2 = client.get(f"/api/v1/conversations/{sid}/messages",
                    headers=student["headers"])
    assert r2.status_code == 200
    assert r2.json()["data"]["items"] == [], "回滚后不得残留孤立用户消息"


def test_normal_chat_persists_both_messages(client, student, fake_llm):
    """用例2（正常路径回归）：正常对话后用户消息与助手消息都落库。"""
    sid = _make_session(client, student["headers"])
    fake_llm["chat"].script("这是助手回答。")
    fake_llm["extract"].script_json([])          # chat_turn 记忆抽取：无候选
    r = client.post(f"/api/v1/conversations/{sid}/chat",
                    json={"message": "你好"}, headers=student["headers"])
    assert r.status_code == 200, r.text

    r2 = client.get(f"/api/v1/conversations/{sid}/messages",
                    headers=student["headers"])
    msgs = r2.json()["data"]["items"]
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[0]["content"] == "你好"
    assert msgs[1]["content"] == "这是助手回答。"
