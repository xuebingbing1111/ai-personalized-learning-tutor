"""提示词注册表：所有提示词集中管理（EDU-FR-025 / NFR 可维护性）。

用法：
    from prompts.registry import render
    system = render("requirement_system", today="2026-11-05")
    user   = render("requirement_user", raw_text="我想三个月学会Python...")
"""
from __future__ import annotations

from prompts import chat_prompts, memory_prompts, plan_prompts, requirement_prompts

# name -> 模板字符串（各模块用 PROMPTS dict 定义）
_TEMPLATES: dict[str, str] = {}
for _m in (requirement_prompts, plan_prompts, chat_prompts, memory_prompts):
    _TEMPLATES.update(_m.PROMPTS)


def get(name: str) -> str:
    if name not in _TEMPLATES:
        raise KeyError(f"提示词 {name!r} 不存在，可用：{sorted(_TEMPLATES)}")
    return _TEMPLATES[name]


def render(name: str, **vars) -> str:
    """按名字取模板并填充变量。缺变量会立刻报错（宁可早失败）。"""
    return get(name).format(**vars)


def names() -> list[str]:
    return sorted(_TEMPLATES)
