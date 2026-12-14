"""U18/L1 回归测试：clean_json_text 改为提取「第一个完整平衡的 JSON 值」。

验证行为（缺陷 L1）：
- 旧实现取「第一个 { 或 [ 到最后一个 } 或 ]」，多片段输出时会截出
  非法内容（如闲话里的数组 + 正式对象拼接在一起）；
- 修复后：扫描括号配对（考虑字符串内的括号与转义）产出候选，
  多候选时逐个 json.loads 尝试——优先取可解析的「对象」（链层解析目标
  恒为 JSON 对象，闲话里夹带的数组示例应被跳过）；
  找不到候选时返回原文，让上层 parse_json 抛出明确的 ValueError。
"""
from __future__ import annotations

import pytest

from chains.common import clean_json_text, parse_json


def test_skips_leading_array_extracts_object():
    """① 多片段输出：跳过先出现的闲话数组，取到后面的对象。"""
    text = '说明 [1,2] 结果 {"a":3}'
    assert clean_json_text(text) == '{"a":3}'


def test_unclosed_fence_with_complete_json_still_extractable():
    """② 未闭合代码围栏：只要 JSON 本身配平就能提取。"""
    text = '```json\n{"a": 1}\n'          # 学生常见：忘了闭合 ```
    assert clean_json_text(text) == '{"a": 1}'


def test_unclosed_fence_with_incomplete_json_fails_cleanly():
    """② 未闭合围栏且 JSON 也不完整：不抛奇怪异常，给出明确 ValueError。"""
    text = '```json\n{"a": 1'             # 围栏与 JSON 双双未闭合
    with pytest.raises(ValueError):
        parse_json(text)


def test_prose_noise_before_and_after():
    """③ 前后干扰文字：剥掉闲话拿到 JSON 本体。"""
    text = '好的，这是你要的 JSON：{"ok": true} 请查收，祝学习顺利！'
    assert clean_json_text(text) == '{"ok": true}'


def test_nested_objects_and_braces_inside_strings():
    """④ 嵌套对象与字符串内的括号：配对计数必须感知字符串与转义。

    字符串里的 {y}、(x)、转义引号都不应破坏配对扫描。
    """
    text = ('前置文字 {"name": "f(x) {y} \\" z", "nested": '
            '{"arr": [1, {"c": 2}]}} 后置文字')
    obj = parse_json(text)
    assert obj["name"] == 'f(x) {y} " z'
    assert obj["nested"]["arr"] == [1, {"c": 2}]


def test_garbage_without_json_raises_value_error():
    """完全没有 JSON：返回原文，parse_json 抛明确 ValueError（不静默写错）。"""
    with pytest.raises(ValueError):
        parse_json("我不会输出 JSON，抱歉")


def test_bare_array_still_supported():
    """纯数组输出（围栏/闲话都没有）也能提取——保持向后兼容。"""
    assert clean_json_text("[1, 2, 3]") == "[1, 2, 3]"
