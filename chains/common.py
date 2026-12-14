"""链公共件：JSON 清洗 / 解析、重试、降级（EDU-FR-026 / BR-009）。

被 chains 和 memory 共用 —— 它不 import 任何业务模块，避免循环依赖。
"""
from __future__ import annotations

import json
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


def _balanced_json_candidates(text: str) -> list[str]:
    """扫描文本，产出所有「顶层配平」的 JSON 候选片段（对象或数组）。

    为什么不用正则/首尾截取（旧实现的缺陷 L1）：模型输出常夹带闲话，
    「第一个 { 到最后一个 }」会把两个独立片段拼成非法文本。
    本实现逐起点扫描：
    - 用栈深度计数配平，遇自配平点截出一个候选；
    - in_str/esc 状态保证字符串内的 { } [ ] " 与转义 \\" 不破坏配对；
    - 括号类型不匹配（如 [ 以 } 收尾）直接废弃该起点。
    最后只保留【顶层】候选——嵌套在其它候选内部的片段（如裸数组里的
    内层对象）不是独立值，必须剔除，否则"优先取对象"会错拿内层。
    """
    spans: list[tuple[int, int]] = []          # (start, end) 半开区间
    open_to_close = {"{": "}", "[": "]"}
    for start, ch in enumerate(text):
        if ch not in open_to_close:
            continue
        close_char = open_to_close[ch]
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(text)):
            c = text[i]
            if in_str:
                # 字符串内部：只关心转义与收引号，其余字符（含括号）不计数
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
                continue
            if c == '"':
                in_str = True
            elif c in "{[":
                depth += 1
            elif c in "}]":
                depth -= 1
                if depth == 0:
                    if c == close_char:
                        # 自配平点：截出一个完整候选，继续扫下一个起点
                        spans.append((start, i + 1))
                    break           # 类型不匹配的配平（如 [..}）也停止，废弃该起点
        # 扫到文本结尾仍未配平（未闭合）-> 不产出候选

    # 剔除嵌套片段：按起点排序，起点落在上一个已保留片段内部的直接丢弃
    spans.sort()
    top_level: list[tuple[int, int]] = []
    last_end = -1
    for s, e in spans:
        if s >= last_end:
            top_level.append((s, e))
            last_end = e
    return [text[s:e] for s, e in top_level]


def clean_json_text(text: str) -> str:
    """从模型输出中提取「第一个完整平衡的 JSON 值」（U18/L1）。

    策略：
    1. 扫描全部配平候选，逐个 json.loads 尝试；
    2. 多候选时【优先返回可解析的对象（dict）】——链层解析目标恒为 JSON
       对象，闲话里先出现的数组示例（如"说明 [1,2] 结果 {...}"）应被跳过；
    3. 无对象但有可解析候选 -> 返回第一个可解析的（兼容纯数组输出）；
    4. 全部不可解析 -> 返回最后一个候选原文，让上层 parse_json 抛出
       带位置的明确 ValueError（不静默写错）；
    5. 没有任何候选（完全没出现括号对）-> 返回原文（strip 后）。
    """
    t = (text or "").strip()
    first_parseable: str | None = None
    last_candidate: str | None = None
    for cand in _balanced_json_candidates(t):
        last_candidate = cand
        try:
            value = json.loads(cand)
        except json.JSONDecodeError:
            continue                   # 配平但内容非法（如 {bad json}）-> 跳过
        if isinstance(value, dict):
            return cand                # 优先对象：命中即返回
        if first_parseable is None:
            first_parseable = cand
    if first_parseable is not None:
        return first_parseable
    if last_candidate is not None:
        return last_candidate
    return t


def parse_json(text: str) -> Any:
    """尽力把模型输出解析成 JSON；失败抛 ValueError（调用方决定重试还是降级）。"""
    cleaned = clean_json_text(text)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise ValueError(f"模型输出不是合法 JSON：{e.msg}（位置 {e.pos}）") from e


def parse_model(text: str, model_cls: type[T]) -> T:
    """解析并校验成 Pydantic 模型；失败抛 ValueError（含校验错误摘要）。"""
    obj = parse_json(text)
    try:
        return model_cls.model_validate(obj)
    except ValidationError as ve:
        msgs = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}"
            for e in ve.errors(include_url=False))
        raise ValueError(f"结构校验未通过：{msgs}") from ve


def step_logger(name: str):
    """简单步骤计时/打点（教程里教的可观测性最小实现）。"""
    from core.logging import get_logger
    from core.timing import timer
    logger = get_logger(name)

    def log(step: str, **kv):
        logger.info("step=%s %s", step, " ".join(f"{k}={v}" for k, v in kv.items()))
    return logger, timer


class ChainFallback:
    """降级结果容器：链失败时给接口层一个结构化的"为什么失败"。"""

    def __init__(self, chain_name: str, reason: str):
        self.chain_name = chain_name
        self.reason = reason

    def to_dict(self) -> dict:
        return {"fallback": True, "chain": self.chain_name, "reason": self.reason}
