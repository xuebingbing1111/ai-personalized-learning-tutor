"""学生自配模型配置接口（PLAN_AI导师界面升级 M04，5 端点）。

安全红线（沿用既有约定）：
- student_id 一律从 token 注入（get_current_student），永不信任请求体；
- 所有查询按本人过滤（ModelConfigRepo.get_owned 双条件），
  越权访问返回 404（与既有话术一致：不泄露资源是否存在）；
- api_key 服务端存储，【所有响应一律回显脱敏值】（mask_key），永不明文。

业务规则：
- 每学生最多 10 条配置（防滥用；数量校验在 API 层，Repo 只提供计数）；
- 同一时刻最多 1 条 is_active（切换走 Repo.set_active 单事务先清后设）；
- 删除 active 配置后本人自然无 active → 对话回退系统默认模型（零配置可用）。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from api.envelope import ok, page
from core.deps import get_current_student
from core.errors import BusinessRuleError, NotFoundError
from db.orm import Student, get_db
from db.repositories import ModelConfigRepo
from models.api import ModelConfigIn, ModelConfigOut, ModelConfigUpdate

router = APIRouter(prefix="/api/v1/models", tags=["models"])

# 每学生配置数量上限（用户拍板：多份可切换，上限 10 条防滥用）
MAX_MODEL_CONFIGS = 10


def mask_key(api_key: str) -> str:
    """API Key 脱敏：保留末 4 位，前缀 sk-****；不足 8 位全部星号。

    为什么不足 8 位全星号：短 key 的「末 4 位」占比过高（如 6 位 key 泄露
    2/3 内容），失去脱敏意义，直接全部遮盖更安全。
    返回值形如：sk-****abcd 或 ****。
    """
    if not api_key or len(api_key) < 8:
        return "****"
    return f"sk-****{api_key[-4:]}"


def _to_out(cfg) -> dict:
    """ORM 对象 → 响应字典（api_key 强制脱敏；本模块唯一出口，防遗漏）。"""
    out = ModelConfigOut(
        config_id=cfg.config_id, name=cfg.name, model_name=cfg.model_name,
        base_url=cfg.base_url, api_key=mask_key(cfg.api_key),
        is_active=bool(cfg.is_active),
        created_at=cfg.created_at, updated_at=cfg.updated_at)
    return out.model_dump()


def _get_owned_or_404(db: Session, config_id: str, student_id: str):
    """取本人配置；不存在或不属于本人一律 404（越权与不存在同话术）。"""
    cfg = ModelConfigRepo.get_owned(db, config_id, student_id)
    if cfg is None:
        raise NotFoundError("模型配置不存在或无权访问")
    return cfg


@router.get("/configs")
def list_configs(student: Student = Depends(get_current_student),
                 db: Session = Depends(get_db)) -> dict:
    """列出本人全部模型配置（api_key 脱敏回显）。"""
    rows = ModelConfigRepo.list_by_student(db, student.student_id)
    return page([_to_out(c) for c in rows])


@router.post("/configs")
def create_config(body: ModelConfigIn,
                  student: Student = Depends(get_current_student),
                  db: Session = Depends(get_db)) -> dict:
    """新增模型配置（每学生上限 10 条；api_key 非空校验在 DTO 层完成）。"""
    # 数量校验：按学生隔离统计，只限本人
    if ModelConfigRepo.count_by_student(db, student.student_id) >= MAX_MODEL_CONFIGS:
        raise BusinessRuleError(f"模型配置最多 {MAX_MODEL_CONFIGS} 条，请先删除后再添加")
    cfg = ModelConfigRepo.create(
        db, student_id=student.student_id, name=body.name,
        model_name=body.model_name, base_url=body.base_url, api_key=body.api_key)
    return ok(_to_out(cfg), message="模型配置已创建")


@router.put("/configs/{config_id}")
def update_config(config_id: str, body: ModelConfigUpdate,
                  student: Student = Depends(get_current_student),
                  db: Session = Depends(get_db)) -> dict:
    """更新配置（api_key 传脱敏值或空 → 保留原 key 不覆盖）。

    关键安全逻辑：前端回显的 api_key 是脱敏值，用户不改 key 直接保存时
    提交的仍是脱敏值——若照单全收会把库中的完整 key 覆盖成 sk-****abcd，
    自配模型将永远无法调用。因此：只有「非空且 ≠ 当前脱敏值」的 key 才视为
    真实新 key 更新。
    """
    cfg = _get_owned_or_404(db, config_id, student.student_id)

    # model_dump(exclude_unset=True)：只取用户显式传入的字段（未传 = 不改）
    fields = body.model_dump(exclude_unset=True)
    new_key = fields.pop("api_key", None)
    if new_key is not None and new_key.strip() and new_key != mask_key(cfg.api_key):
        # 真实新 key：非空、非脱敏值 → 才允许覆盖原 key
        fields["api_key"] = new_key
    # 其余情况（None/空串/脱敏值）不放入 fields → Repo.update 保留原 key

    updated = ModelConfigRepo.update(db, config_id, student.student_id,
                                     **fields) if fields else cfg
    return ok(_to_out(updated), message="模型配置已更新")


# 注意：此路由必须注册在 /configs/{config_id} 之前，
# 否则字面量 "active" 会被动态参数 {config_id} 吞掉导致 404 语义错误
@router.delete("/configs/active")
def clear_active_config(student: Student = Depends(get_current_student),
                        db: Session = Depends(get_db)) -> dict:
    """取消激活：清空本人的 active 配置，对话回退系统默认模型。

    幂等：本人本无激活配置时同样返回成功（天然处于默认态）。
    """
    cleared = ModelConfigRepo.clear_active(db, student.student_id)
    return ok(message="已回退系统默认模型" if cleared else "当前已是系统默认模型")


@router.delete("/configs/{config_id}")
def delete_config(config_id: str,
                  student: Student = Depends(get_current_student),
                  db: Session = Depends(get_db)) -> dict:
    """删除配置；若是 active 配置，行被删除后本人自然无 active（回退默认模型）。"""
    if not ModelConfigRepo.delete(db, config_id, student.student_id):
        raise NotFoundError("模型配置不存在或无权访问")
    return ok(message="模型配置已删除")


@router.put("/configs/{config_id}/active")
def set_active_config(config_id: str,
                      student: Student = Depends(get_current_student),
                      db: Session = Depends(get_db)) -> dict:
    """切换当前对话模型（同事务先清本人旧 active 再设新 active，保证唯一性）。"""
    cfg = ModelConfigRepo.set_active(db, config_id, student.student_id)
    if cfg is None:
        raise NotFoundError("模型配置不存在或无权访问")
    return ok(_to_out(cfg), message="已切换当前对话模型")
