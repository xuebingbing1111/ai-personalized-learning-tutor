"""pytest 公共夹具：临时 SQLite + 可脚本化的假 LLM。

关键点：
1. DB_PATH 必须在 import app 之前设置（settings 只在 import 时读一次环境变量）。
2. 所有链都是 `from llm.factory import get_model` 的模块级导入，
   所以 monkeypatch 要打在每个消费模块的名字空间上，而不是 llm.factory。
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import uuid

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_TMP_DB = ROOT / ".tmp_test.db"
# 连 -wal / -shm 一起清：U08 起 SQLite 启用 WAL 模式，残留会导致下一个测试进程
# 打开"半截事务"的库，出现诡异的脏读/锁错误
for _suffix in ("", "-wal", "-shm"):
    _p = pathlib.Path(str(_TMP_DB) + _suffix)
    if _p.exists():
        _p.unlink()
os.environ["DB_PATH"] = str(_TMP_DB)
# U02：注入非默认测试密钥（U01 起 validate_security_config 会拒绝空/默认密钥，
# 不注入则所有走 TestClient 的用例在 lifespan 阶段就启动失败）
os.environ["JWT_SECRET"] = "test-only-jwt-secret-do-not-use-in-prod"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402

from app import app  # noqa: E402  # noqa: F401  (import 时 engine 已指向测试库)


# ------------------------------------------------------------------ 假模型
class FakeModel:
    """可脚本化的假 LLM：按队列依次吐 AIMessage。

    - script(*msgs):  排队若干响应（str 或 AIMessage）
    - script_json(*objs): 排队若干 JSON 响应
    - script_tool_calls(*calls): 排队若干带 tool_calls 的响应
    未脚本化的调用返回占位文本（测试断言不会误把它当真实回答）。
    """

    def __init__(self, name: str):
        self.name = name
        self.responses: list = []
        self.calls: list = []

    def reset(self) -> "FakeModel":
        """清空脚本队列。"""
        self._queue = []
        self.responses = []
        return self

    def script(self, *msgs) -> "FakeModel":
        """追加若干响应（str 或 AIMessage）。连续调用按顺序排队。"""
        self._queue = getattr(self, "_queue", [])
        self._queue.extend(msgs)
        self.responses = self._queue
        return self

    def script_json(self, *objs) -> "FakeModel":
        """追加若干 JSON 响应。"""
        self._queue = getattr(self, "_queue", [])
        self._queue.extend(
            AIMessage(content=json.dumps(o, ensure_ascii=False)) for o in objs)
        self.responses = self._queue
        return self

    def script_tool_calls(self, *calls) -> "FakeModel":
        """追加若干带 tool_calls 的响应。每个元素是一次 invoke 的响应。"""
        self._queue = getattr(self, "_queue", [])
        for c in calls:
            self._queue.append(AIMessage(content="", tool_calls=list(c)))
        self.responses = self._queue
        return self

    def bind_tools(self, tools=None, **kwargs):          # noqa: ARG002
        return self                                      # 支持工具绑定

    def invoke(self, messages, config=None, **kwargs):   # noqa: ARG002
        self.calls.append(messages)
        if self.responses:
            msg = self.responses.pop(0)
            if isinstance(msg, str):
                msg = AIMessage(content=msg)
            return msg
        return AIMessage(content=f"[{self.name}: 未脚本化的调用]")


@pytest.fixture
def fake_llm(monkeypatch):
    """给 5 个消费模块注入假模型，返回 {purpose: FakeModel}。"""
    import chains.chat_chain as chat_mod
    import chains.plan_chain as plan_mod
    import chains.requirement_chain as req_mod
    import memory.conflict as conflict_mod
    import memory.extractor as extractor_mod

    fakes = {"extract": FakeModel("extract"), "plan": FakeModel("plan"),
             "chat": FakeModel("chat"), "reconcile": FakeModel("reconcile")}
    monkeypatch.setattr(req_mod, "get_model",
                        lambda purpose="default", **kw: fakes["extract"])
    monkeypatch.setattr(plan_mod, "get_model",
                        lambda purpose="default", **kw: fakes["plan"])
    monkeypatch.setattr(chat_mod, "get_model",
                        lambda purpose="default", **kw: fakes["chat"])
    monkeypatch.setattr(extractor_mod, "get_model",
                        lambda purpose="default", **kw: fakes["extract"])
    monkeypatch.setattr(conflict_mod, "get_model",
                        lambda purpose="default", **kw: fakes["reconcile"])
    return fakes


# ------------------------------------------------------------------ HTTP 客户端 / 学生
@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def student(client):
    """注册一个随机学生，返回 {name, id, token, headers}。"""
    name = f"stu_{uuid.uuid4().hex[:8]}"
    r = client.post("/api/v1/auth/register",
                    json={"name": name, "password": "pass12345",
                          "level": "零基础"})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    return {"name": name, "id": d["student_id"], "token": d["access_token"],
            "headers": {"Authorization": f"Bearer {d['access_token']}"}}


@pytest.fixture
def student_b(client):
    """第二个学生：隔离测试用（EDU-AT-008）。"""
    name = f"stu_{uuid.uuid4().hex[:8]}"
    r = client.post("/api/v1/auth/register",
                    json={"name": name, "password": "pass12345",
                          "level": "有基础"})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    return {"name": name, "id": d["student_id"], "token": d["access_token"],
            "headers": {"Authorization": f"Bearer {d['access_token']}"}}


# ------------------------------------------------------------------ 计划数据工厂
def _days_from_today(n: int) -> str:
    from datetime import date, timedelta
    return (date.today() + timedelta(days=n)).isoformat()


def valid_plan_json() -> dict:
    """一份能通过全部业务校验的计划（课程名精确匹配种子课程）。"""
    t2, t31, t60 = _days_from_today(2), _days_from_today(31), _days_from_today(60)
    return {
        "goal": "三个月掌握 Python 基础并入门面向对象",
        "start_date": t2,
        "end_date": t60,
        "daily_minutes": 120,
        "stages": [
            {
                "stage_name": "基础阶段",
                "start_date": t2,
                "end_date": t31,
                "goal": "掌握 Python 基础语法",
                "tasks": [
                    {"title": "Python 编程入门：变量与数据类型",
                     "due_date": _days_from_today(3), "planned_minutes": 60,
                     "stage": "基础阶段",
                     "completion_criteria": "能独立写出变量并打印"},
                    {"title": "Python 编程入门：循环与函数",
                     "due_date": _days_from_today(5), "planned_minutes": 60,
                     "stage": "基础阶段",
                     "completion_criteria": "能写九九乘法表"},
                ],
            },
            {
                "stage_name": "进阶阶段",
                "start_date": t31,
                "end_date": t60,
                "goal": "理解面向对象",
                "tasks": [
                    {"title": "Python 面向对象与进阶：类与对象",
                     "due_date": _days_from_today(35), "planned_minutes": 90,
                     "stage": "进阶阶段",
                     "completion_criteria": "能定义带方法的类"},
                ],
            },
        ],
    }


@pytest.fixture
def confirmed_plan(client, student, fake_llm):
    """走完整流程：存需求 -> 生成草稿 -> 确认。

    返回 dict(draft_id, plan_id, tasks, headers)。
    """
    fake_llm["extract"].script_json([])          # 记忆抽取：无候选
    r = client.post("/api/v1/requirements",
                    json={"learning_goal": "三个月掌握 Python 基础",
                          "current_level": "零基础",
                          "target_date": _days_from_today(90),
                          "daily_minutes": 120, "weak_topics": ["循环"]},
                    headers=student["headers"])
    assert r.status_code == 200, r.text

    fake_llm["plan"].script_json(valid_plan_json())
    r = client.post("/api/v1/plans/generate", headers=student["headers"])
    assert r.status_code == 200, r.text
    draft_id = r.json()["data"]["draft_id"]

    fake_llm["extract"].script_json([])          # plan_confirmed 记忆抽取
    r = client.post(f"/api/v1/plans/drafts/{draft_id}/confirm",
                    headers=student["headers"])
    assert r.status_code == 200, r.text
    plan_id = r.json()["data"]["plan_id"]

    tasks = client.get("/api/v1/tasks", headers=student["headers"]) \
        .json()["data"]["items"]
    return {"draft_id": draft_id, "plan_id": plan_id, "tasks": tasks,
            "headers": student["headers"]}
