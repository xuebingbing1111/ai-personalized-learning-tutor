"""学习辅导对话链：检索记忆 -> 组装上下文 -> 工具调用循环 -> 回答（EDU-FR-026~031）。

这是整个系统的"主循环"：模型可以调用工具（查进度/查课程/建计划/改任务），
工具结果喂回模型，直到模型给出最终回答。最多 3 轮工具调用（防死循环）。
"""
from __future__ import annotations

from core.logging import get_logger
from db.orm import SessionLocal
from db.repositories import PlanRepo, StudentRepo, TaskRepo
from llm.factory import get_model
from memory.retriever import build_context_block, hybrid_search
from memory.short_term import build_history_block
from prompts.registry import render
from services.progress_service import compute_completion_rate
from tools.registry import build_langchain_tools, dispatch

logger = get_logger(__name__)

MAX_TOOL_ROUNDS = 3


# ------------------------------------------------------------------ 上下文
def prepare_context(db, student_id: str, session_id: str, question: str) -> dict:
    """四块上下文：学生、记忆、进度、历史。全部按 student_id 隔离。"""
    stu = StudentRepo.get_by_id(db, student_id)
    student_block = (f"姓名：{stu.name}；水平：{stu.level or '未知'}"
                     if stu else "（学生资料缺失）")

    plan = PlanRepo.current(db, student_id)
    if plan:
        progress = compute_completion_rate(
            TaskRepo.counts(db, student_id, plan_id=plan.plan_id))
        progress_block = (
            f"当前计划：{plan.goal}（{plan.start_date} ~ {plan.end_date}）\n"
            f"任务总数：{progress['total']}，已完成：{progress['done']}，"
            f"完成率：{progress['completion_percent']}（程序按数据库计算）")
    else:
        progress_block = "（该学生暂无生效中的学习计划）"

    # 长期记忆：混合检索一次，既要文本块（进提示词）也要结构化列表（回给前端）
    hits = hybrid_search(db, student_id, question)
    if hits:
        memory_block = "\n".join(
            f"- [{m.memory_type}] {m.memory_key}：{m.content}" for m in hits)
    else:
        memory_block = "（暂无相关长期记忆）"
    used_memories = [{"memory_id": m.memory_id, "memory_type": m.memory_type,
                      "memory_key": m.memory_key, "content": m.content}
                     for m in hits]

    return {
        "student_block": student_block,
        "memory_block": memory_block,
        "used_memories": used_memories,
        "progress_block": progress_block,
        "history_block": build_history_block(session_id, student_id,
                                             limit=12) if session_id else "（新会话）",
    }


# ------------------------------------------------------------------ 主循环
def chat(student_id: str, session_id: str, question: str) -> dict:
    """一轮对话：返回 {answer, tool_calls, used_memories}。"""
    with SessionLocal() as db:
        blocks = prepare_context(db, student_id, session_id, question)

    system = render("chat_system", **blocks)
    messages = [("system", system), ("human", question)]

    model = get_model("chat")
    tools = build_langchain_tools(student_id)

    # bind_tools：让模型知道可以调工具（部分测试模型不支持，兜底裸调用）
    try:
        bound = model.bind_tools(tools)
    except Exception as exc:              # noqa: BLE001
        logger.warning("bind_tools 不可用，退化为纯文本对话：%s", exc)
        bound = model

    tool_trace: list[dict] = []
    for round_no in range(1, MAX_TOOL_ROUNDS + 1):
        resp = bound.invoke(messages)
        msg = resp if hasattr(resp, "tool_calls") else None

        calls = list(getattr(msg, "tool_calls", None) or [])
        if not calls:
            answer = resp.text if hasattr(resp, "text") else str(resp)
            return {"answer": answer, "tool_calls": tool_trace,
                    "used_memories": blocks["used_memories"]}

        # 有工具调用：执行并把结果作为 tool 消息追加
        messages.append(resp)
        for call in calls:
            name = call.get("name", "")
            args = call.get("args", {}) or {}
            observation = dispatch(name, args, student_id)   # ★ 强制注入 student_id
            tool_trace.append({"tool": name, "args": args,
                               "round": round_no})
            logger.info("chat 工具调用 round=%d tool=%s", round_no, name)
            from langchain_core.messages import ToolMessage
            messages.append(ToolMessage(content=observation,
                                        tool_call_id=call.get("id", "") or name))
        # 继续下一轮，让模型看到工具结果

    # 工具轮次用尽：强制收尾（不带工具再问一次）
    final = model.invoke(messages)
    answer = final.text if hasattr(final, "text") else str(final)
    return {"answer": answer, "tool_calls": tool_trace,
            "used_memories": blocks["used_memories"]}


# ------------------------------------------------------------------ 事件后记忆
def chat_with_memory(student_id: str, session_id: str, question: str) -> dict:
    """chat + 对话轮结束后的记忆抽取（BR-013：source=chat_turn 走低频白名单）。"""
    result = chat(student_id, session_id, question)
    from memory.long_term import remember_on_event
    full_text = f"学生说：{question}\n导师答：{result['answer']}"
    try:
        result["memory_updates"] = remember_on_event(
            student_id, full_text, "chat_turn")
    except Exception as exc:              # noqa: BLE001 —— 记忆失败不影响对话
        logger.warning("对话后记忆写入失败（忽略）：%s", exc)
        result["memory_updates"] = []
    return result
