"""U11/M3 回归测试：需求解析的修复重试必须把「模型原始输出」喂回提示词。

验证行为（缺陷 M3）：
- 旧实现把学生原话当作 previous_output 传给 _repair，导致模型在修复时
  看到的是自己的"出错上下文"缺失——它需要看到自己上一次到底输出了什么；
- 修复后：_repair 收到的 previous_output 是模型原始输出（raw_output），
  而非学生原话；同时占位符改名为 model_previous_output 以表意。

验证手段：用 conftest 的 FakeModel 打桩，捕获第二次调用的提示词内容断言。
"""
from __future__ import annotations

import json

import pytest

from chains.requirement_chain import parse_requirement
from prompts.registry import get, render


def _content(msg) -> str:
    """兼容两种消息形态：LangChain 消息对象（有 .content）/ (role, text) 元组。

    chains 传入的可能是元组形式（FakeModel 原样记录），统一取文本部分。
    """
    if hasattr(msg, "content"):
        return msg.content
    if isinstance(msg, tuple) and len(msg) == 2:
        return str(msg[1])
    return str(msg)


def test_repair_receives_model_output_not_user_text(fake_llm):
    """修复重试的提示词应包含模型上一次的原始输出，且不包含学生原话。

    场景：第一次模型输出垃圾文本（解析失败）-> 触发 _repair；
    第二次模型输出合法 JSON（修复成功，不走降级）。
    断言：第二次调用的 user 消息 = requirement_repair 渲染结果，
    其中含垃圾输出原文、不含学生原话。
    """
    garbage = "抱歉我不能输出 JSON"
    raw_text = "学生原话专属标记ABC123：我想三个月学会Python"

    fake_llm["extract"].script(
        garbage,                                       # 第一次：垃圾输出 -> 解析失败
        json.dumps({                                   # 第二次：修复成功
            "learning_goal": "学会 Python",
            "current_level": "零基础",
            "target_date": None,
            "daily_minutes": None,
            "weak_topics": [],
        }, ensure_ascii=False),
    )
    result = parse_requirement(raw_text)

    # 修复成功：不应降级（证明 _repair 路径真实走到了）
    assert result["degraded"] is False
    assert result["parsed"]["learning_goal"] == "学会 Python"

    # 两次调用：第一次解析 + 第二次修复
    calls = fake_llm["extract"].calls
    assert len(calls) == 2
    repair_user_msg = _content(calls[1][1])            # (system, human) 中的 human

    # ★ 核心断言：修复提示词里有模型原始输出
    assert garbage in repair_user_msg
    # ★ 核心断言：修复提示词里没有学生原话（M3 缺陷回归点）
    assert raw_text not in repair_user_msg


def test_repair_template_uses_renamed_placeholder():
    """占位符改名为 model_previous_output（表意：这是模型上一次的输出）。

    - 模板中应出现新占位符；
    - 用新占位符渲染成功；
    - 用旧占位符名 previous_output 渲染应抛 KeyError（宁可早失败，不静默）。
    """
    tpl = get("requirement_repair")
    assert "model_previous_output" in tpl

    rendered = render("requirement_repair", errors="缺少字段",
                      model_previous_output='{"goal": null}')
    assert '{"goal": null}' in rendered
    assert "缺少字段" in rendered

    with pytest.raises(KeyError):
        render("requirement_repair", errors="e", previous_output="old-name")
