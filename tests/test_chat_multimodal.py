"""多模态对话测试（PLAN_对话能力升级 A04/A05/A06/A07）。

验证行为（FakeModel 打桩捕获 messages / extra_body）：
① 带文档附件的 chat → 模型收到含 `<document filename="…">` 定界文本的 human 消息；
② 带图片附件的 chat → human 消息为 LangChain 多模态 content 列表，
   含 image_url 的 base64 data URL 结构；
③ thinking=low/max → 模型工厂收到 extra_body 注入
   enable_thinking=True + thinking_budget 1024 / -1（max 档）；
④ web_search=True → extra_body 注入 enable_search=True；
⑤ 附件元数据在 GET messages 响应中回显；
⑥ chat 异常 → 附件 message_id 绑定随事务一并回滚（单事务一致性）；
⑦ 越权附件绑定（拿他人 attachment_id 发消息）→ 404，且消息不落库；
⑧ 上游返回「参数不支持」类 400 → 包装为 4006/4007/4008 业务错误。
"""
from __future__ import annotations

import base64

import pytest

import api.v1.uploads as uploads_mod
import chains.chat_chain as chat_mod
from db.orm import SessionLocal
from db.repositories import AttachmentRepo

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0" * 64          # 真 PNG 魔数
DOC_TEXT = "第一章 函数的定义：函数是可复用的代码块。"


@pytest.fixture(autouse=True)
def _tmp_uploads_dir(tmp_path, monkeypatch):
    """上传目录重定向到临时目录（与 test_uploads 同理，不污染项目目录）。"""
    from core.config import settings
    monkeypatch.setattr(settings, "uploads_dir", str(tmp_path / "uploads"))


def _upload(client, headers, name: str, content: bytes, mime: str) -> dict:
    """上传附件并返回元数据 dict。"""
    r = client.post("/api/v1/uploads",
                    files={"file": (name, content, mime)}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["data"]


def _make_session(client, headers) -> str:
    r = client.post("/api/v1/conversations", json={"title": "多模态测试"},
                    headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["data"]["session_id"]


def _chat(client, headers, sid: str, **extra):
    payload = {"message": "请看看这些材料"}
    payload.update(extra)
    return client.post(f"/api/v1/conversations/{sid}/chat",
                       json=payload, headers=headers)


def _human_contents(fake) -> list:
    """取假模型最近一次 invoke 收到的所有 human 消息的内容部分。

    chat_chain 用元组 ("human", content) 传消息，FakeModel 原样保存；
    content 可能是 str（纯文本）或 list[dict]（多模态 content 列表）。
    """
    msgs = fake.calls[-1]
    return [m[1] for m in msgs if m[0] == "human"]


# ------------------------------------------------------------------ ① 文档定界
def test_document_attachment_builds_document_block(client, student, fake_llm):
    """① 带文档附件 → 模型收到含 <document filename="…"> 定界文本的 human 消息。"""
    att = _upload(client, student["headers"], "notes.txt",
                  DOC_TEXT.encode("utf-8"), "text/plain")
    fake_llm["chat"].script("已阅读文档并总结。")
    fake_llm["extract"].script_json([])          # chat_turn 记忆抽取：无候选

    sid = _make_session(client, student["headers"])
    r = _chat(client, student["headers"], sid,
              attachment_ids=[att["attachment_id"]])
    assert r.status_code == 200, r.text

    humans = _human_contents(fake_llm["chat"])
    assert humans, "模型应至少收到一条 human 消息"
    content = humans[-1]
    assert isinstance(content, str), "纯文档附件不升级为多模态 content 列表"
    # M1 防注入约定：文档用 XML 标签定界，文件名进属性
    assert '<document filename="notes.txt">' in content
    assert DOC_TEXT in content


# ------------------------------------------------------------------ ② 图片 base64
def test_image_attachment_builds_image_url_parts(client, student, fake_llm):
    """② 带图片附件 → human 消息升级为多模态 content 列表（image_url base64）。"""
    att = _upload(client, student["headers"], "photo.png",
                  PNG_BYTES, "image/png")
    fake_llm["chat"].script("我看到了图片。")
    fake_llm["extract"].script_json([])

    sid = _make_session(client, student["headers"])
    r = _chat(client, student["headers"], sid,
              attachment_ids=[att["attachment_id"]])
    assert r.status_code == 200, r.text

    content = _human_contents(fake_llm["chat"])[-1]
    assert isinstance(content, list), "含图片时必须升级为 LangChain content 列表"
    types = [p["type"] for p in content]
    assert "text" in types and "image_url" in types
    img_part = next(p for p in content if p["type"] == "image_url")
    url = img_part["image_url"]["url"]
    assert url.startswith("data:image/png;base64,")
    # base64 解码后必须是原始上传字节（链路无损）
    b64 = url.split(",", 1)[1]
    assert base64.b64decode(b64) == PNG_BYTES


# ------------------------------------------------------------------ ③ 深度思考档位
def test_thinking_level_injects_extra_body(client, student, fake_llm, monkeypatch):
    """③ thinking=low/max → 工厂收到 enable_thinking + budget 1024 / -1。"""
    captured: dict = {}

    def fake_get_model(purpose="default", **kw):
        """打桩：捕获工厂收到的 kwargs（extra_body 注入通道）。"""
        captured.update(kw)
        return fake_llm["chat"]

    monkeypatch.setattr(chat_mod, "get_model", fake_get_model)
    fake_llm["chat"].script("深度思考后的回答。")
    fake_llm["extract"].script_json([])

    sid = _make_session(client, student["headers"])
    r = _chat(client, student["headers"], sid, thinking_level="low")
    assert r.status_code == 200, r.text
    assert captured["extra_body"] == {"enable_thinking": True,
                                      "thinking_budget": 1024}
    # 教学级简化：档位非 off 时 system 追加深度分析提示（软约束）
    system_text = [m[1] for m in fake_llm["chat"].calls[-1]
                   if m[0] == "system"][-1]
    assert "深度分析" in system_text

    r = _chat(client, student["headers"], sid, thinking_level="max")
    assert r.status_code == 200, r.text
    assert captured["extra_body"]["thinking_budget"] == -1   # 极致档：不限预算


# ------------------------------------------------------------------ ④ 联网搜索
def test_web_search_injects_extra_body(client, student, fake_llm, monkeypatch):
    """④ web_search=True → extra_body 注入 enable_search=True。"""
    captured: dict = {}

    def fake_get_model(purpose="default", **kw):
        captured.update(kw)
        return fake_llm["chat"]

    monkeypatch.setattr(chat_mod, "get_model", fake_get_model)
    fake_llm["chat"].script("结合搜索结果的回答。")
    fake_llm["extract"].script_json([])

    sid = _make_session(client, student["headers"])
    r = _chat(client, student["headers"], sid, web_search=True)
    assert r.status_code == 200, r.text
    assert captured["extra_body"] == {"enable_search": True}


# ------------------------------------------------------------------ ⑤ 附件回显
def test_attachments_echoed_in_messages(client, student, fake_llm):
    """⑤ GET messages：发过附件的用户消息回显附件元数据，其它消息为空数组。"""
    att = _upload(client, student["headers"], "notes.txt",
                  DOC_TEXT.encode("utf-8"), "text/plain")
    fake_llm["chat"].script("回答。")
    fake_llm["extract"].script_json([])

    sid = _make_session(client, student["headers"])
    r = _chat(client, student["headers"], sid,
              attachment_ids=[att["attachment_id"]])
    assert r.status_code == 200, r.text

    items = client.get(f"/api/v1/conversations/{sid}/messages",
                       headers=student["headers"]).json()["data"]["items"]
    user_items = [m for m in items if m["role"] == "user"]
    assistant_items = [m for m in items if m["role"] == "assistant"]
    assert user_items[0]["attachments"] == [
        {"attachment_id": att["attachment_id"], "filename": "notes.txt",
         "kind": "document", "size": att["size"]}]
    assert assistant_items[0]["attachments"] == []   # 助手消息无附件


# ------------------------------------------------------------------ ⑥ 事务回滚
def test_attachment_binding_rolls_back_on_chat_failure(client, student,
                                                       fake_llm, monkeypatch):
    """⑥ chat 异常 → 附件 message_id 绑定随同一事务回滚（不留脏绑定）。

    验证点：绑定写在「用户消息落库之后、LLM 调用之前」，若 LLM 抛异常，
    单事务回滚必须同时撤销消息行与附件行的 message_id 更新。
    """
    class _BoomModel:
        """invoke 必抛异常的假模型：模拟 LLM 宕机。"""

        def bind_tools(self, tools=None, **kwargs):          # noqa: ARG002
            return self

        def invoke(self, messages, config=None, **kwargs):   # noqa: ARG002
            raise RuntimeError("模拟 LLM 宕机")

    monkeypatch.setattr(chat_mod, "get_model",
                        lambda purpose="default", **kw: _BoomModel())

    att = _upload(client, student["headers"], "notes.txt",
                  DOC_TEXT.encode("utf-8"), "text/plain")
    sid = _make_session(client, student["headers"])
    r = _chat(client, student["headers"], sid,
              attachment_ids=[att["attachment_id"]])
    assert r.status_code >= 500, r.text          # 统一错误信封

    # 消息整体回滚：会话内不留任何消息
    items = client.get(f"/api/v1/conversations/{sid}/messages",
                       headers=student["headers"]).json()["data"]["items"]
    assert items == [], "回滚后不得残留孤立用户消息"

    # 附件绑定回滚：message_id 必须仍是 NULL（先传后绑状态）
    with SessionLocal() as db:
        row = AttachmentRepo.get_owned(db, att["attachment_id"],
                                       student["id"])
        assert row is not None
        assert row.message_id is None, "事务回滚后附件不得残留 message_id 绑定"


# ------------------------------------------------------------------ ⑦ 越权附件绑定
def test_chat_with_foreign_attachment_rejected(client, student, student_b,
                                               fake_llm):
    """⑦ 越权红线：把他人上传的 attachment_id 塞进自己的 chat 请求 → 404。

    安全语义：附件查询必须双条件（attachment_id + student_id）过滤；
    越权与不存在同话术 404/2003，且本轮任何消息不得落库。
    """
    foreign_att = _upload(client, student_b["headers"], "steal.txt",
                          "他人文档内容".encode("utf-8"), "text/plain")
    fake_llm["chat"].script("不该出现的回答。")   # 若放行会产出此文本

    sid = _make_session(client, student["headers"])
    r = _chat(client, student["headers"], sid,
              attachment_ids=[foreign_att["attachment_id"]])
    assert r.status_code == 404, r.text
    assert r.json()["code"] == 2003
    assert "不该出现的回答" not in r.text        # 绝不放行

    # 本轮消息一条不落（校验先于任何写库动作）
    items = client.get(f"/api/v1/conversations/{sid}/messages",
                       headers=student["headers"]).json()["data"]["items"]
    assert items == []


# ------------------------------------------------------------------ ⑧ 不支持能力包装
class _UpstreamParamError(Exception):
    """模拟上游 OpenAI 兼容端点的 400 参数错误（带 status_code 属性）。"""

    status_code = 400

    def __init__(self, message: str):
        super().__init__(message)


def _patch_boom(monkeypatch, exc: Exception) -> None:
    """把 chat 链模型替换为 invoke 必抛指定异常的假模型。"""

    class _BoomModel:
        def bind_tools(self, tools=None, **kwargs):          # noqa: ARG002
            return self

        def invoke(self, messages, config=None, **kwargs):   # noqa: ARG002
            raise exc

    monkeypatch.setattr(chat_mod, "get_model",
                        lambda purpose="default", **kw: _BoomModel())


def test_web_search_unsupported_wrapped_4006(client, student, monkeypatch):
    """⑧a 上游 400 提到 enable_search → 包装为 4006「当前模型不支持联网搜索」。"""
    _patch_boom(monkeypatch, _UpstreamParamError(
        "Invalid parameter: enable_search is not supported by model deepseek-test"))
    sid = _make_session(client, student["headers"])
    r = _chat(client, student["headers"], sid, web_search=True)
    assert r.status_code == 400, r.text
    body = r.json()
    assert body["code"] == 4006
    assert "联网搜索" in body["message"]
    # 话术含建议（不假装搜过，也给出可行出路）
    assert "qwen" in body["message"].lower()


def test_thinking_unsupported_wrapped_4007(client, student, monkeypatch):
    """⑧b 上游 400 提到 enable_thinking → 包装为 4007「当前模型不支持深度思考」。"""
    _patch_boom(monkeypatch, _UpstreamParamError(
        "Invalid parameter: enable_thinking is not supported by model deepseek-test"))
    sid = _make_session(client, student["headers"])
    r = _chat(client, student["headers"], sid, thinking_level="low")
    assert r.status_code == 400, r.text
    body = r.json()
    assert body["code"] == 4007
    assert "深度思考" in body["message"]


def test_vision_unsupported_wrapped_4008(client, student, fake_llm, monkeypatch):
    """⑧c 纯文本模型收图片 → 上游 400 提到 image → 包装为 4008 提示换 VL 模型。

    前置：先真实上传一张图片（通过归属校验），上游模型对图片消息报
    「不支持 image」类 400 → 端点包装为 4008「当前模型不支持图片输入」。
    """
    _patch_boom(monkeypatch, _UpstreamParamError(
        "Invalid request: this model does not support image input"))
    att = _upload(client, student["headers"], "photo.png", PNG_BYTES, "image/png")

    sid = _make_session(client, student["headers"])
    r = _chat(client, student["headers"], sid,
              attachment_ids=[att["attachment_id"]])
    assert r.status_code == 400, r.text
    body = r.json()
    assert body["code"] == 4008
    assert "图片" in body["message"]
    assert "vl" in body["message"].lower()       # 话术含建议（如 qwen-vl-plus）
