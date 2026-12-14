"""附件上传与元数据接口（PLAN_对话能力升级 A02）。

安全设计：
- 白名单按【扩展名】双分类：图片（png/jpg/jpeg/webp/gif/bmp，≤10MB）/
  文档（pdf/docx/txt/md/csv/json，≤20MB）；白名单外（含 exe/视频等）
  一律 422 + 3002 业务错误，绝不静默接受；
- 磁盘路径只用 uuid 命名（uploads/{student_id}/{uuid}{ext}）：原始文件名
  只存 DB 供展示——防路径穿越（攻击文件名如 "../../.env" 永远到不了
  磁盘路径），防同名覆盖，防不可见字符/超长文件名撑爆文件系统；
- 扩展名也取自白名单映射（ext 本身先过白名单才允许出现在磁盘路径里）；
- 配额：每人总配额 100MB、附件数上限 50 个（超限 422 + 3001）；
- 越权红线：GET 单个附件按 attachment_id + student_id 双条件过滤，
  越权与不存在同话术 404/2003。
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, UploadFile
from sqlalchemy.orm import Session

from api.envelope import ok
from core.config import ROOT_DIR, settings
from core.deps import get_current_student
from core.errors import (BusinessRuleError, FileTypeUnsupportedError,
                         NotFoundError)
from db.orm import Student, get_db
from db.repositories import AttachmentRepo

router = APIRouter(prefix="/api/v1/uploads", tags=["uploads"])

# 类型白名单（A02 拍板）：后缀（小写、不含点）→ 分类
IMAGE_EXTS = {"png", "jpg", "jpeg", "webp", "gif", "bmp"}
DOC_EXTS = {"pdf", "docx", "txt", "md", "csv", "json"}

IMAGE_MAX_BYTES = 10 * 1024 * 1024    # 图片类单文件上限 10MB
DOC_MAX_BYTES = 20 * 1024 * 1024      # 文档类单文件上限 20MB
TOTAL_QUOTA_BYTES = 100 * 1024 * 1024  # 每人总配额 100MB
MAX_ATTACHMENT_COUNT = 50             # 每人附件数上限

# 常见类型的 MIME 兜底表：客户端可能不传 content_type（此时 UploadFile 为空）
_DEFAULT_MIME = {
    "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
    "webp": "image/webp", "gif": "image/gif", "bmp": "image/bmp",
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain", "md": "text/markdown", "csv": "text/csv",
    "json": "application/json",
}


@router.post("")
async def upload(file: UploadFile,
                 student: Student = Depends(get_current_student),
                 db: Session = Depends(get_db)) -> dict:
    """上传附件（multipart: file）——先传后绑，返回元数据供 chat 绑定。

    异步说明：UploadFile.read() 是异步 IO（大文件走临时文件），端点用
    async def；20MB 上限内一次读入内存可控。
    """
    filename = file.filename or ""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

    # 1) 白名单分类：不在名单内的后缀（exe/视频/无后缀）一律 3002 拒绝
    if ext in IMAGE_EXTS:
        kind, max_bytes = "image", IMAGE_MAX_BYTES
    elif ext in DOC_EXTS:
        kind, max_bytes = "document", DOC_MAX_BYTES
    else:
        raise FileTypeUnsupportedError(
            "不支持的文件类型：图片支持 png/jpg/jpeg/webp/gif/bmp，"
            "文档支持 pdf/docx/txt/md/csv/json")

    content = await file.read()
    size = len(content)
    # 2) 单文件大小：按分类限额校验（先分类后限额，避免文档走图片限额）
    if size > max_bytes:
        raise BusinessRuleError(
            f"文件超过大小限制（{kind}最大 {max_bytes // (1024 * 1024)}MB），请压缩后重试")

    # 3) 配额：总字节数 + 附件个数（先校验后落盘，超限不写任何东西）
    used = AttachmentRepo.total_size(db, student.student_id)
    if used + size > TOTAL_QUOTA_BYTES:
        raise BusinessRuleError(
            "存储配额已用尽（每人 100MB），请删除旧附件或清理会话后再上传")
    if AttachmentRepo.count_by_student(db, student.student_id) >= MAX_ATTACHMENT_COUNT:
        raise BusinessRuleError(
            f"附件数量已达上限（{MAX_ATTACHMENT_COUNT} 个），请删除旧附件后再上传")

    # 4) 落盘：路径只用 uuid 命名（防路径穿越/同名覆盖——原始文件名只进 DB）
    mime = file.content_type or _DEFAULT_MIME.get(ext, "application/octet-stream")
    upload_root = ROOT_DIR / settings.uploads_dir
    target_dir = upload_root / student.student_id
    target_dir.mkdir(parents=True, exist_ok=True)   # 按学生分目录，便于配额清理
    stored_name = f"{uuid.uuid4().hex}.{ext}"       # ext 已过白名单，可信
    rel_path = f"{settings.uploads_dir}/{student.student_id}/{stored_name}"
    (target_dir / stored_name).write_bytes(content)

    # 5) 落库（上传端点独立提交：不属于 chat 单事务——附件可先传后绑多次使用）
    att = AttachmentRepo.create(db, student_id=student.student_id,
                                filename=filename, mime=mime, kind=kind,
                                size=size, path=rel_path)
    return ok({"attachment_id": att.attachment_id, "filename": att.filename,
               "kind": att.kind, "size": att.size}, message="上传成功")


@router.get("/{attachment_id}")
def get_attachment(attachment_id: str,
                   student: Student = Depends(get_current_student),
                   db: Session = Depends(get_db)) -> dict:
    """查询单个附件元数据（供前端预览校验）。

    越权红线：attachment_id + student_id 双条件过滤；越权与不存在同话术
    404/2003，不泄露附件存在性。永不返回服务端磁盘路径（path 仅内部使用）。
    """
    att = AttachmentRepo.get_owned(db, attachment_id, student.student_id)
    if att is None:
        raise NotFoundError("附件不存在或无权访问")
    return ok({"attachment_id": att.attachment_id, "filename": att.filename,
               "mime": att.mime, "kind": att.kind, "size": att.size,
               "message_id": att.message_id, "created_at": att.created_at})
