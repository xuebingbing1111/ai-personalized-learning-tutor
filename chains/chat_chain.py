"""学习辅导对话链：检索记忆 -> 组装上下文 -> 工具调用循环 -> 回答（EDU-FR-026~031）。

这是整个系统的"主循环"：模型可以调用工具（查进度/查课程/建计划/改任务），
工具结果喂回模型，直到模型给出最终回答。最多 3 轮工具调用（防死循环）。

安全改造（U06/M1 提示词注入防护）：
- system 只保留角色/准则/防注入条款；学生资料、进度、记忆、历史对话全部
  作为「数据块」放进 user 消息，用 XML 风格标签定界，并做 XML 转义防标签逃逸。

事务改造（U10/M7）：
- chat / chat_with_memory 改为接收调用方传入的 db 会话，不再内部自开
  SessionLocal()，让「写用户消息 -> 调 LLM -> 写助手消息」贯穿同一事务，
  LLM/工具异常时可整体回滚、不留孤立用户消息。

自配模型接入（PLAN_AI导师界面升级 M07）：
- chat 主链的模型获取改为：查本人 is_active 的自配配置 → 有则
  build_custom_model(cfg)，无则走原工厂 get_model("chat")（零配置可用）。
- 自配模型【构造失败必须向上抛错，绝不静默回退默认】——否则用户会误以为
  自己在用自配模型。工具调用循环 / 记忆检索 / 事务逻辑完全不动。
- 需求解析链 / 计划生成链不受影响（仍走系统默认，拍板决策 2）。

多模态与模型能力注入（PLAN_对话能力升级 A05/A06）：
- 图片附件 → LangChain 多模态 content 列表（image_url base64 data URL）；
- 文档附件 → 服务端解析文本后以 <document filename="…"> 定界并入 user 消息
  （XML 转义沿用 M1 防注入约定）；无附件时消息构造与旧版完全一致（零回归）；
- thinking_level / web_search → 经 OpenAI 兼容 extra_body 通道注入
  （enable_thinking+thinking_budget / enable_search）；不支持的模型由上游
  返回参数错误，chat 端点用 translate_upstream_error 包装为 4006/4007/4008。
"""
from __future__ import annotations

import base64
from xml.sax.saxutils import escape as xml_escape

import httpx

from core.config import ROOT_DIR
from core.errors import (AppError, BusinessRuleError, ThinkingNotSupportedError,
                         VisionNotSupportedError, WebSearchNotSupportedError)
from core.logging import get_logger
from db.repositories import ModelConfigRepo, PlanRepo, StudentRepo, TaskRepo
from llm.factory import build_custom_model, get_model
from memory.retriever import hybrid_search
from memory.short_term import build_history_block
from prompts.registry import render
from services.file_parse import extract_text
from services.progress_service import compute_completion_rate
from tools.registry import build_langchain_tools, dispatch

logger = get_logger(__name__)

MAX_TOOL_ROUNDS = 3

# 深度思考档位 → thinking_budget 映射（百炼 qwen3 系语义，PLAN 1 节拍板）：
# low=1024 轻量推理 / high=16384 深入推理 / max=-1 不限预算（模型自行决定上限）
THINKING_BUDGET = {"low": 1024, "high": 16384, "max": -1}


def _escape_data(text: str | None) -> str:
    """对进入数据标签的文本做 XML 转义（& < >）。

    为什么：历史消息/记忆内容是用户可控文本，若包含 "</memory>" 这类
    闭合标签，可以伪造"数据块结束"从而把后续内容伪装成指令（标签逃逸）。
    转义后标签字符变成实体，逃逸失效（U06）。
    """
    return xml_escape(text or "")


def _escape_attr(text: str | None) -> str:
    """XML 属性值转义：在 _escape_data 基础上额外转义双引号。

    为什么：文档附件的 filename 进入 <document filename="…"> 属性位，
    原始文件名含双引号时可逃出属性位伪造标签结构（属性位标签逃逸）。
    """
    return xml_escape(text or "", {'"': "&quot;"})


# ------------------------------------------------------------------ 能力注入（A06）
def build_extra_body(thinking_level: str, web_search: bool) -> dict | None:
    """按请求开关组装 OpenAI 兼容 extra_body（百炼/DeepSeek 等通用注入通道）。

    - thinking 非 off → enable_thinking=True + thinking_budget（档位映射见
      THINKING_BUDGET：low=1024 / high=16384 / max=-1）；
    - web_search → enable_search=True（百炼 qwen 系原生，自动联网并引用）。
    都关闭时返回 None（不注入任何扩展参数，与旧请求零差异）。
    """
    extra: dict = {}
    if thinking_level and thinking_level != "off":
        budget = THINKING_BUDGET.get(thinking_level)
        # 未知档位防御：DTO Literal 已约束，这里兜底不注入（不瞎传参数）
        if budget is not None:
            extra["enable_thinking"] = True
            extra["thinking_budget"] = budget
    if web_search:
        extra["enable_search"] = True
    return extra or None


# ------------------------------------------------------------------ 上游错误映射（A05/A06）
def translate_upstream_error(exc: Exception) -> AppError | None:
    """把上游「参数不支持」类 400 错误包装为明确的业务错误（绝不静默假装生效）。

    识别策略（不做视觉模型白名单硬编码）：先尝试发送，上游对不支持的
    参数/输入返回 400 类错误，按错误消息中的参数关键词映射：
    - enable_search → 4006 联网搜索不支持；
    - enable_thinking / thinking_budget → 4007 深度思考不支持；
    - image / vision / multimodal → 4008 视觉消息不支持。
    识别不到具体类型时返回 None —— 调用方保持既有错误包装逻辑
    （LLMError），不破坏现有行为。
    """
    # OpenAI 兼容 SDK 的状态码：openai APIStatusError 有 status_code 属性；
    # httpx.HTTPStatusError 从 response 上取。两者都覆盖，避免厂家差异漏判
    status = getattr(exc, "status_code", None)
    if status is None and isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
    if status != 400:
        return None

    msg = str(exc).lower()
    # 映射顺序：先精确参数名（enable_search/enable_thinking），再视觉关键词——
    # 视觉错误消息措辞多样（image/vision/multimodal），放最后兜底
    if "enable_search" in msg:
        return WebSearchNotSupportedError(
            "当前模型不支持联网搜索，请改用支持搜索的模型（如 qwen3 系列）后再开启联网搜索")
    if "enable_thinking" in msg or "thinking_budget" in msg or "thinking" in msg:
        return ThinkingNotSupportedError(
            "当前模型不支持深度思考，请改用支持推理的模型（如 qwen3 系列）后再开启深度思考")
    if "image" in msg or "vision" in msg or "multimodal" in msg:
        return VisionNotSupportedError(
            "当前模型不支持图片输入，请改用视觉模型（如 qwen-vl-plus）后再发送图片")
    return None


# ------------------------------------------------------------------ 上下文
def prepare_context(db, student_id: str, session_id: str, question: str) -> dict:
    """四块上下文：学生、记忆、进度、历史。全部按 student_id 隔离。

    返回的是【未转义】的原始文本块；XML 转义统一在 chat() 拼装数据块时做，
    保证 prepare_context 的返回值仍可直接用于非提示词场景（如日志/调试）。
    """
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


# ------------------------------------------------------------------ 模型选择
def resolve_chat_model(db, student_id: str, extra_body: dict | None = None):
    """取本轮对话模型：本人激活的自配配置优先，否则系统默认（M07）。

    参数 extra_body（A06）：深度思考/联网搜索的 OpenAI 兼容扩展参数，
    透传给两条构造路径；None 时调用签名与旧版完全一致（既有打桩测试兼容）。

    配置查询的会话取舍说明：复用调用方传入的同一 db 会话做只读 SELECT——
    与主流程共享同一事务视图，读到的配置状态与「写用户消息」一致，
    避免多会话间出现读写不一致；且该查询本身不 commit，不影响外层
    单事务的提交/回滚边界（U10/M7 语义保持不变）。

    回退语义（拍板决策 4）：无激活配置 → get_model("chat") 系统默认，
    零配置可用性不破坏；有激活配置但构造失败 → ModelConfigError 向上抛
    （chat 端点原样透传业务错误码 4005），绝不静默回退默认模型。
    """
    cfg = ModelConfigRepo.get_active(db, student_id)
    if cfg is not None:
        # 构造异常（4005 模型配置无效）向上抛，不回退——见函数 docstring
        # 仅在确有扩展参数时才带 extra_body 调用（兼容旧打桩签名 fake_build(cfg)）
        if extra_body:
            return build_custom_model(cfg, extra_body=extra_body)
        return build_custom_model(cfg)
    if extra_body:
        return get_model("chat", extra_body=extra_body)
    return get_model("chat")


# ------------------------------------------------------------------ 多模态消息构造（A05）
def _build_user_content(question: str, attachments, data_block: str):
    """构造 user 消息内容：无附件返回字符串（与旧版完全一致），有附件按规则升级。

    规则（A05）：
    - 文档附件 → 服务端解析文本（services.file_parse）后并入 user 文本，
      用 <document filename="…"> XML 标签定界；文件名与正文【都转义】，
      沿用 M1 防注入约定（文档内容是用户可控文本，可伪造闭合标签逃逸）；
    - 图片附件 → 升级为 LangChain 多模态 content 列表（image_url base64）；
    - 混合（图片+文档）→ 文档并进文本 part，图片追加 image_url part。
    """
    user_text = render("chat_user", data_block=data_block, question=question)

    doc_blocks: list[str] = []
    image_parts: list[dict] = []
    for att in attachments or []:
        if att.kind == "document":
            # 解析失败抛 3003 业务错误（绝不静默塞空文档给模型）
            text = extract_text(ROOT_DIR / att.path, att.mime, att.filename)
            doc_blocks.append(
                f'<document filename="{_escape_attr(att.filename)}">\n'
                f"{_escape_data(text)}\n</document>")
        elif att.kind == "image":
            try:
                raw = (ROOT_DIR / att.path).read_bytes()
            except OSError as exc:
                # 文件丢失不静默：明确提示重新上传（用户必须知道图片没发出去）
                raise BusinessRuleError(
                    "图片文件读取失败（可能已被移动或删除），请重新上传后再发送") from exc
            b64 = base64.b64encode(raw).decode("ascii")
            image_parts.append({"type": "image_url",
                                "image_url": {"url": f"data:{att.mime};base64,{b64}"}})

    if doc_blocks:
        # 文档块放问题之后：模型按「先上下文数据、再文档、再问题」自然阅读
        user_text = user_text + "\n\n" + "\n\n".join(doc_blocks)
    if image_parts:
        # LangChain 多模态消息格式：content 从 str 升级为 part 列表，
        # 文本 part 在前（含数据块与问题），图片 part 在后
        return [{"type": "text", "text": user_text}] + image_parts
    return user_text


# ------------------------------------------------------------------ 主循环
def chat(db, student_id: str, session_id: str, question: str,
         attachments=None, thinking_level: str = "off",
         web_search: bool = False) -> dict:
    """一轮对话：返回 {answer, tool_calls, used_memories}。

    参数 db：调用方（API 层）传入的数据库会话。U10/M7：与「写用户消息 /
    写助手消息」共用同一会话同一事务，本函数内部不做任何 commit/rollback。

    新增参数（A05/A06，全部带默认值，旧调用点零改动）：
    - attachments: 本人 MessageAttachment 列表（端点已做归属校验），
      None/空列表 = 纯文本对话（零回归）；
    - thinking_level: off/low/high/max → extra_body 注入推理预算；
    - web_search: True → extra_body 注入 enable_search。
    """
    blocks = prepare_context(db, student_id, session_id, question)

    # U06：数据块转义后填充，与问题一起放进 user 消息；
    # system 模板不含任何用户可控变量（防注入条款写在 chat_system 里）
    data_block = render(
        "chat_data",
        student_block=_escape_data(blocks["student_block"]),
        progress_block=_escape_data(blocks["progress_block"]),
        memory_block=_escape_data(blocks["memory_block"]),
        history_block=_escape_data(blocks["history_block"]),
    )
    system = render("chat_system")
    if thinking_level != "off":
        # 教学级简化：在 system 追加一行深度分析提示。注意这只是【软约束】
        # （提示语不保证模型真做推理），真正的推理深度由 extra_body 的
        # thinking_budget 预算控制——两路同时给，互为补充
        system = system + "\n请进行深度分析后再回答。"

    user_content = _build_user_content(question, attachments, data_block)
    messages = [("system", system), ("human", user_content)]

    # A06：深度思考/联网搜索 → OpenAI 兼容 extra_body 通道（见 build_extra_body）
    extra_body = build_extra_body(thinking_level, web_search)
    model = resolve_chat_model(db, student_id, extra_body)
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
def chat_with_memory(db, student_id: str, session_id: str, question: str,
                     attachments=None, thinking_level: str = "off",
                     web_search: bool = False) -> dict:
    """chat + 对话轮结束后的记忆抽取（BR-013：source=chat_turn 走低频白名单）。

    参数 db：与 chat() 相同，来自调用方的同一事务会话。注意记忆抽取
    （remember_on_event）内部自管会话与提交，失败静默不影响对话（BR-013）。
    attachments / thinking_level / web_search 原样透传给 chat（A05/A06）。
    """
    result = chat(db, student_id, session_id, question,
                  attachments=attachments, thinking_level=thinking_level,
                  web_search=web_search)
    from memory.long_term import remember_on_event
    full_text = f"学生说：{question}\n导师答：{result['answer']}"
    try:
        result["memory_updates"] = remember_on_event(
            student_id, full_text, "chat_turn")
    except Exception as exc:              # noqa: BLE001 —— 记忆失败不影响对话
        logger.warning("对话后记忆写入失败（忽略）：%s", exc)
        result["memory_updates"] = []
    return result
