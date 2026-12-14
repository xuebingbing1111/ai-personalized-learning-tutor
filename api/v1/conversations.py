"""会话与辅导对话接口（EDU-FR-036 + FR-014/026；U10/M7 单事务改造）。

U19/L2：消息读取支持 limit（默认 100、上限 500、只返回最新）。
取舍说明：删除了 services/conversation_service.py 中与 API 层重复的
会话实现——该模块无任何代码引用（仅教程文档提及），API 层是唯一实现，
避免"两处逻辑漂移"。若未来出现非 HTTP 调用方，再抽回服务层并让 API 调用它。
U22/L7：ChatIn.session_id 落实——请求体显式指定会话时以 body 为准，
但必须先做归属校验（安全红线：永不信任请求体传入的 session_id）。

多模态扩展（PLAN_对话能力升级 A04/A05/A06）：
- ChatIn.attachment_ids：chat 事务内按 id + student_id 双条件校验归属，
  用户消息落库后回填附件 message_id（先传后绑）；异常回滚时绑定随同一
  事务一并撤销（同一 Session 的 UPDATE 天然参与回滚，无需额外补偿）；
- GET messages：每条消息回显 attachments 元数据（无附件为空数组）；
- thinking_level / web_search：透传 chat 链（extra_body 注入通道）；
- 上游「参数不支持」类 400 错误 → translate_upstream_error 包装为
  4006/4007/4008 业务错误（明确话术 + 改用建议，绝不假装生效）。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from api.envelope import ok, page
from chains.chat_chain import chat_with_memory, translate_upstream_error
from core.deps import get_current_student
from core.errors import AppError, LLMError, NotFoundError
from db.orm import Student, get_db
from db.repositories import (AttachmentRepo, AuditRepo, ConversationRepo,
                             MessageRepo)
from models.api import (ChatIn, ChatOut, CreateConversationIn,
                        RenameConversationIn)

router = APIRouter(prefix="/api/v1/conversations", tags=["conversations"])


@router.post("")
def create(body: CreateConversationIn | None = None,
           student: Student = Depends(get_current_student),
           db: Session = Depends(get_db)) -> dict:
    c = ConversationRepo.create(db, student.student_id,
                                body.title if body else None)
    return ok({"session_id": c.session_id, "title": c.title,
               "status": c.status, "created_at": c.created_at},
              message="会话已创建")


@router.get("")
def list_all(include_archived: bool = False,
             student: Student = Depends(get_current_student),
             db: Session = Depends(get_db)) -> dict:
    rows = ConversationRepo.list_of(db, student.student_id, include_archived)
    return page([{"session_id": c.session_id, "title": c.title,
                  "status": c.status, "created_at": c.created_at}
                 for c in rows])


@router.get("/{session_id}/messages")
def messages(session_id: str,
             limit: int = Query(default=100, ge=1, le=500,
                                description="返回最新的 N 条消息（默认 100，上限 500）"),
             student: Student = Depends(get_current_student),
             db: Session = Depends(get_db)) -> dict:
    """读取会话消息（U19/L2）。

    limit 语义：只返回【最新】的 limit 条（按时间升序返回，便于前端续渲染）。
    上限 500：防止一次请求拉全量历史（长会话/恶意拉取）。

    A04：每条消息回显 attachments 附件元数据（无附件为空数组），
    前端据此渲染图片缩略/文档名 chip。
    """
    if ConversationRepo.get(db, session_id, student.student_id) is None:
        raise NotFoundError("会话不存在或无权访问")
    rows = MessageRepo.history(db, session_id, limit=limit)
    # 批量取本人附件并按 message_id 分组（一次查询，避免 N+1）
    att_map = AttachmentRepo.list_by_message_ids(
        db, student.student_id, [m.message_id for m in rows])
    return page([{"message_id": m.message_id, "role": m.role,
                  "content": m.content, "created_at": m.created_at,
                  "attachments": [
                      {"attachment_id": a.attachment_id,
                       "filename": a.filename, "kind": a.kind,
                       "size": a.size}
                      for a in att_map.get(m.message_id, [])]}
                 for m in rows])


@router.post("/{session_id}/chat")
def chat(session_id: str, body: ChatIn,
         student: Student = Depends(get_current_student),
         db: Session = Depends(get_db)) -> dict:
    """核心接口：一轮辅导对话（工具调用 + 记忆检索 + 记忆写入）。

    U10/M7 事务改造：写用户消息 -> 调 LLM -> 写助手消息 -> 审计，全部在
    同一 Session 同一事务，任一环节异常整体回滚，不留孤立用户消息。

    U22/L7 + 安全红线：请求体可显式指定 session_id（DTO 声明字段落实），
    但必须先校验该会话【属于当前学生】（student_id 从 token 注入），
    不属于则拒绝且不写任何消息；未指定时沿用 URL 路径的 session_id。

    A04 附件校验：attachment_ids 按 id + student_id 双条件查询本人附件，
    数量对不上（不存在/非本人）→ 404/2003 越权拒绝，校验先于任何写库；
    绑定动作（回填 message_id，先传后绑）在事务内、用户消息落库之后执行。
    """
    # 归属校验：body.session_id 优先，未带则用路径 session_id（两者都必须归属本人）
    target_session = body.session_id or session_id
    if ConversationRepo.get(db, target_session, student.student_id) is None:
        # 404 不泄露会话是否存在（越权与不存在同话术）
        raise NotFoundError("会话不存在或无权访问")

    # 附件归属校验（先于写库，安全红线：请求体传入的 id 不可信）。
    # 先在端点内去重保持顺序；get_owned_many 只返回本人附件，
    # 返回数量与去重后请求数量对不上 → 有不存在或非本人的 id → 越权 404
    attachments = []
    if body.attachment_ids:
        attachments = AttachmentRepo.get_owned_many(
            db, body.attachment_ids, student.student_id)
        if len(attachments) != len(set(body.attachment_ids)):
            raise NotFoundError("附件不存在或无权访问")

    import time
    t0 = time.perf_counter()
    try:
        # 同一事务内的三步写入（commit=False 均只入暂存，不单独提交）
        user_msg = MessageRepo.add(db, target_session, "user", body.message,
                                   commit=False)
        db.flush()   # materialize：让 message_id 立即可用（default 在 flush 时生成）
        # 附件绑定（先传后绑）：回填 message_id。UPDATE 立即执行但【不提交】，
        # 与消息写入同处一个事务——LLM 异常整体回滚时，用户消息与附件绑定
        # 一并撤销（同一 Session 天然保证，无需额外补偿逻辑）
        if attachments:
            AttachmentRepo.bind_message(
                db, [a.attachment_id for a in attachments],
                student.student_id, user_msg.message_id)
        result = chat_with_memory(db, student.student_id, target_session,
                                  body.message, attachments=attachments,
                                  thinking_level=body.thinking_level,
                                  web_search=body.web_search)
        MessageRepo.add(db, target_session, "assistant", result["answer"],
                        commit=False)
        AuditRepo.log(db, action="chat", student_id=student.student_id,
                      target=target_session, commit=False,
                      detail=f"tools={len(result.get('tool_calls', []))}")
        db.commit()                       # 全部成功才一次性提交
    except Exception as exc:              # noqa: BLE001
        db.rollback()                     # 整体回滚：本轮用户消息不落库
        # LLMError 等已带明确话术的异常原样抛出；其余统一转成对外安全话术。
        # PLAN M07：自配模型构造失败（ModelConfigError 4005）等 AppError
        # 业务异常也原样透传——用户必须看到「模型配置无效」而非模糊的服务
        # 不可用（绝不静默回退默认模型）。
        if isinstance(exc, AppError):
            raise
        # A05/A06：上游「参数不支持」类 400（enable_search/enable_thinking/
        # image 关键词）→ 包装为 4006/4007/4008 业务错误；识别不出具体类型
        # 返回 None，保持既有错误包装逻辑（不破坏现有测试）
        mapped = translate_upstream_error(exc)
        if mapped is not None:
            raise mapped from exc
        raise LLMError("学习辅导服务暂时不可用，请稍后重试") from exc
    elapsed = int((time.perf_counter() - t0) * 1000)

    out = ChatOut(session_id=target_session, answer=result["answer"],
                  used_memories=result.get("used_memories", []),
                  tool_calls=result.get("tool_calls", []),
                  elapsed_ms=elapsed)
    return ok(out.model_dump(), message="ok")


@router.delete("/{session_id}")
def archive(session_id: str,
            student: Student = Depends(get_current_student),
            db: Session = Depends(get_db)) -> dict:
    if not ConversationRepo.set_status(db, session_id, student.student_id,
                                       "archived"):
        raise NotFoundError("会话不存在或无权访问")
    return ok(message="会话已归档")


@router.put("/{session_id}/title")
def rename(session_id: str, body: RenameConversationIn,
           student: Student = Depends(get_current_student),
           db: Session = Depends(get_db)) -> dict:
    """重命名会话（R01）。

    路由顺序说明：/{session_id}/title 为带方法 PUT 的子路径，
    与现有 GET /{session_id}/messages、POST /{session_id}/chat、
    DELETE /{session_id} 均不冲突（HTTP 方法 + 路径段数均不同）。

    归属校验：student_id 从 token 注入（安全红线），Repo 层双条件过滤，
    不存在/非本人一律 404（code 2003），不泄露会话存在性。
    """
    if not ConversationRepo.update_title(db, session_id,
                                         student.student_id, body.title):
        # 越权与不存在同话术：404 不区分两种情况
        raise NotFoundError("会话不存在或无权访问")
    return ok(message="已重命名")
