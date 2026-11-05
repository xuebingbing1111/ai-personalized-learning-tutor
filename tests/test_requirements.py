"""学习需求接口测试（EDU-FR-001~003 / AT-001 / AT-009）。"""
from __future__ import annotations

from tests.conftest import _days_from_today


def test_parse_complete(client, student, fake_llm):
    fake_llm["extract"].script_json({
        "learning_goal": "学会 Python 做数据分析",
        "current_level": "零基础",
        "target_date": "2027-06-30",
        "daily_minutes": 90,
        "weak_topics": ["循环", ""],       # 空串应被清洗掉
    })
    r = client.post("/api/v1/requirements/parse",
                    json={"text": "我想学Python做数据分析，零基础，每天90分钟"},
                    headers=student["headers"])
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["missing_fields"] == []
    assert d["follow_up_question"] is None
    assert d["parsed"]["learning_goal"] == "学会 Python 做数据分析"
    assert d["degraded"] is False


def test_parse_missing_fields_asks_follow_up(client, student, fake_llm):
    """EDU-AT-001：缺字段 -> 系统追问，不直接生成计划。"""
    fake_llm["extract"].script_json({
        "learning_goal": "我想学Python",
        "current_level": None, "target_date": None, "daily_minutes": None,
    })
    r = client.post("/api/v1/requirements/parse",
                    json={"text": "我想学Python"},
                    headers=student["headers"])
    assert r.status_code == 200
    d = r.json()["data"]
    assert "current_level" in d["missing_fields"]
    assert d["follow_up_question"]
    assert "基础" in d["follow_up_question"]


def test_parse_degrades_on_garbage(client, student, fake_llm):
    """EDU-AT-009：模型输出非预期结构 -> 重试 -> 降级追问，不写业务数据。"""
    fake_llm["extract"].script(
        "抱歉我不能输出 JSON", "还是不行 {invalid json")
    r = client.post("/api/v1/requirements/parse",
                    json={"text": "随便说点啥"},
                    headers=student["headers"])
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["degraded"] is True
    assert len(d["missing_fields"]) == 4
    assert d["follow_up_question"]


def test_save_and_current(client, student, fake_llm):
    fake_llm["extract"].script_json([])    # 记忆抽取无候选
    r = client.post("/api/v1/requirements",
                    json={"learning_goal": "三个月学会 Python 基础",
                          "current_level": "零基础",
                          "target_date": _days_from_today(90),
                          "daily_minutes": 60, "weak_topics": ["循环", "循环"]},
                    headers=student["headers"])
    assert r.status_code == 200
    # 弱主题去重
    r = client.get("/api/v1/requirements/current", headers=student["headers"])
    d = r.json()["data"]
    assert d["learning_goal"] == "三个月学会 Python 基础"
    assert d["weak_topics"] == ["循环"]
    assert d["status"] == "active"


def test_save_supersedes_old(client, student, fake_llm):
    fake_llm["extract"].script_json([], [])
    for goal in ("第一个目标", "第二个目标"):
        r = client.post("/api/v1/requirements",
                        json={"learning_goal": goal, "current_level": "零基础",
                              "target_date": _days_from_today(90),
                              "daily_minutes": 60, "weak_topics": []},
                        headers=student["headers"])
        assert r.status_code == 200
    r = client.get("/api/v1/requirements/current", headers=student["headers"])
    assert r.json()["data"]["learning_goal"] == "第二个目标"


def test_patch_goal(client, student, fake_llm):
    fake_llm["extract"].script_json([])
    client.post("/api/v1/requirements",
                json={"learning_goal": "旧目标", "current_level": "零基础",
                      "target_date": _days_from_today(90),
                      "daily_minutes": 60, "weak_topics": []},
                headers=student["headers"])
    r = client.patch("/api/v1/requirements/current",
                     json={"learning_goal": "新目标：转行数据分析"},
                     headers=student["headers"])
    assert r.status_code == 200
    r = client.get("/api/v1/requirements/current", headers=student["headers"])
    assert r.json()["data"]["learning_goal"] == "新目标：转行数据分析"


def test_patch_requires_existing(client, student):
    r = client.patch("/api/v1/requirements/current",
                     json={"learning_goal": "xx"},
                     headers=student["headers"])
    assert r.status_code == 404


def test_invalid_daily_minutes_rejected(client, student, fake_llm):
    fake_llm["extract"].script_json([])
    r = client.post("/api/v1/requirements",
                    json={"learning_goal": "目标", "current_level": "零基础",
                          "target_date": _days_from_today(90),
                          "daily_minutes": 5, "weak_topics": []},
                    headers=student["headers"])
    assert r.status_code == 422          # < 15 分钟，参数校验拦截
