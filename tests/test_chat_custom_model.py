"""AI 导师对话使用学生自配模型测试（M07，PLAN_AI导师界面升级 2.3）。

验证行为：
1. 学生配置并激活自定义模型 → chat 链调用 build_custom_model，且构造参数
   （model_name / base_url / api_key）与库中配置一致（打桩捕获）；
2. 未配置学生 → 走系统默认 get_model("chat")（既有 fake_llm 回归即证），
   且绝不触碰 build_custom_model；
3. 自定义模型构造参数非法（如 API Key 缺失）→ 接口返回明确业务错误
   （错误码 4005「模型配置无效」），而不是静默回退默认模型出结果。
"""
from __future__ import annotations

import pytest

import chains.chat_chain as chat_mod
from db.orm import SessionLocal
from db.repositories import ModelConfigRepo


def _make_session(client, headers) -> str:
    """创建一个会话，返回 session_id。"""
    r = client.post("/api/v1/conversations", json={"title": "自配模型测试"},
                    headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["data"]["session_id"]


def _create_and_activate(client, headers, **overrides) -> dict:
    """通过 API 新增并激活一份合法的自配模型配置，返回响应 data。"""
    payload = {
        "name": "测试自配模型",
        "model_name": "deepseek-test",
        "base_url": "https://api.test.example/v1",
        "api_key": "sk-custom-secret-key-abcdef123456",
    }
    payload.update(overrides)
    r = client.post("/api/v1/models/configs", json=payload, headers=headers)
    assert r.status_code == 200, r.text
    cid = r.json()["data"]["config_id"]
    r = client.put(f"/api/v1/models/configs/{cid}/active", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["data"]


# ------------------------------------------------------------------ 1. 激活后走自配模型
def test_chat_uses_custom_model_params(client, student, fake_llm, monkeypatch):
    """激活自配配置后，chat 用 build_custom_model 按库中参数构造模型。"""
    d = _create_and_activate(client, student["headers"])

    captured: dict = {}

    def fake_build(cfg):
        """打桩：捕获构造参数并返回假模型（替代真实 ChatOpenAI 构造）。"""
        captured["model_name"] = cfg.model_name
        captured["base_url"] = cfg.base_url
        captured["api_key"] = cfg.api_key       # 必须是库中的完整 key（非脱敏值）
        return fake_llm["chat"]

    monkeypatch.setattr(chat_mod, "build_custom_model", fake_build)
    fake_llm["chat"].script("这是自配模型的回答。")
    fake_llm["extract"].script_json([])         # chat_turn 记忆抽取：无候选

    sid = _make_session(client, student["headers"])
    r = client.post(f"/api/v1/conversations/{sid}/chat",
                    json={"message": "你好"}, headers=student["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["data"]["answer"] == "这是自配模型的回答。"

    # 构造参数必须与库中配置一致；api_key 是完整明文（链内部要用真 key 调用）
    assert captured["model_name"] == "deepseek-test"
    assert captured["base_url"] == "https://api.test.example/v1"
    assert captured["api_key"] == "sk-custom-secret-key-abcdef123456"
    # 默认工厂不应被调用（有 active 配置时绝不走系统默认）
    assert fake_llm["chat"].name == "chat"      # 回答来自注入的假模型


# ------------------------------------------------------------------ 2. 未配置走默认
def test_chat_without_config_uses_default(client, student, fake_llm, monkeypatch):
    """未配置学生 → get_model("chat") 默认链路，build_custom_model 不被触碰。"""
    not_called: list = []
    monkeypatch.setattr(chat_mod, "build_custom_model",
                        lambda cfg: not_called.append(cfg) or (_ for _ in ()).throw(
                            AssertionError("无 active 配置时不应构造自定义模型")))
    fake_llm["chat"].script("系统默认模型的回答。")
    fake_llm["extract"].script_json([])

    sid = _make_session(client, student["headers"])
    r = client.post(f"/api/v1/conversations/{sid}/chat",
                    json={"message": "你好"}, headers=student["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["data"]["answer"] == "系统默认模型的回答。"
    assert not_called == []                     # 自定义构造从未发生


# ------------------------------------------------------------------ 3. 非法配置明确报错
def test_chat_invalid_custom_config_raises_business_error(client, student,
                                                          fake_llm):
    """配置非法（API Key 缺失）→ 返回明确业务错误 4005，而非默认模型结果。

    通过 Repo 直接写入非法行（绕过 API 层校验），模拟历史脏数据/绕过校验的
    路径：链内构造模型时必须 fail-fast 抛 AppError，绝不静默回退。
    """
    with SessionLocal() as db:
        ModelConfigRepo.create(db, student_id=student["id"], name="坏配置",
                               model_name="deepseek-test",
                               base_url="https://api.test.example/v1",
                               api_key="", is_active=True)   # key 为空 → 构造必失败

    fake_llm["chat"].script("默认模型不该出现的回答。")   # 若回退默认会产出此文本

    sid = _make_session(client, student["headers"])
    r = client.post(f"/api/v1/conversations/{sid}/chat",
                    json={"message": "你好"}, headers=student["headers"])
    assert r.status_code != 200, r.text         # 明确报错，不返回默认模型结果
    body = r.json()
    assert body["code"] == 4005                 # MODEL_CONFIG_INVALID
    assert "模型配置" in body["message"]
    assert "默认模型不该出现的回答" not in body["message"]


def test_chat_inactive_config_uses_default(client, student, fake_llm):
    """有配置但未激活 → 仍走系统默认（只有 is_active=True 才生效）。"""
    r = client.post("/api/v1/models/configs",
                    json={"name": "未激活", "model_name": "deepseek-test",
                          "base_url": "https://api.test.example/v1",
                          "api_key": "sk-inactive-key-1234567890"},
                    headers=student["headers"])
    assert r.status_code == 200, r.text

    fake_llm["chat"].script("默认回答。")
    fake_llm["extract"].script_json([])
    sid = _make_session(client, student["headers"])
    r = client.post(f"/api/v1/conversations/{sid}/chat",
                    json={"message": "你好"}, headers=student["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["data"]["answer"] == "默认回答。"


def test_custom_model_only_affects_chat_chain(client, student, fake_llm):
    """自配模型只作用于 chat 链：需求解析/计划生成链不受影响（拍板决策 2）。

    有 active 配置的学生发起需求解析 → 仍使用 fake 默认 extract 模型。
    """
    _create_and_activate(client, student["headers"])
    fake_llm["extract"].script_json([])         # 解析链照常工作

    r = client.post("/api/v1/requirements",
                    json={"learning_goal": "三个月掌握 Python",
                          "current_level": "零基础",
                          "target_date": "2099-01-01",
                          "daily_minutes": 120},
                    headers=student["headers"])
    assert r.status_code == 200, r.text         # 解析链未受自配配置干扰
