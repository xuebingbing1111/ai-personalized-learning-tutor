"""附件上传与文档解析测试（PLAN_对话能力升级 A02/A03/A07）。

验证行为：
1. 上传白名单与限额（A02）：
   ① png 上传成功 → 200 返回元数据（attachment_id/filename/kind/size）；
   ② exe 后缀 → 422（错误码 3002 文件类型不支持）；
   ③ 20MB+ 假文档 → 422（超过文档类 20MB 上限）；
   ④ 学生 A 访问学生 B 的附件 → 404（越权红线：双条件过滤）；
   ⑤ 总配额 100MB 模拟（mock 已用量）→ 422（错误码 3001）；
   ⑥ 附件数上限 50 模拟 → 422（错误码 3001）。
2. 文档解析（A03）：pdf/docx/txt 均能提取出内容；超长文本截断到 8000 字
   并带「…[文档过长已截断]」尾巴（防上下文爆炸）。
"""
from __future__ import annotations

import io
import pathlib

import pytest

import api.v1.uploads as uploads_mod
from services.file_parse import MAX_DOC_CHARS, TRUNCATE_SUFFIX, extract_text

# 真 PNG 魔数开头的字节（端点只按后缀白名单校验，不解析内容；
# 但用真魔数构造更贴近真实上传行为）
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0" * 64


@pytest.fixture(autouse=True)
def _tmp_uploads_dir(tmp_path, monkeypatch):
    """把上传目录重定向到临时目录：测试不污染项目根下的 uploads/。

    为什么打在 settings 上：uploads 端点每次请求都从 settings.uploads_dir
    取根目录（不缓存路径），运行期改配置即刻生效。
    """
    from core.config import settings
    monkeypatch.setattr(settings, "uploads_dir", str(tmp_path / "uploads"))


def _upload(client, headers, name: str, content: bytes, mime: str):
    """multipart 上传辅助：返回响应。"""
    return client.post("/api/v1/uploads",
                       files={"file": (name, content, mime)}, headers=headers)


# ------------------------------------------------------------------ 1. 上传端点
def test_png_upload_success(client, student):
    """用例①：png 上传成功 → 200 返回附件元数据。"""
    r = _upload(client, student["headers"], "hello.png", PNG_BYTES, "image/png")
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["attachment_id"], "必须返回 attachment_id 供 chat 绑定"
    assert d["filename"] == "hello.png"
    assert d["kind"] == "image"
    assert d["size"] == len(PNG_BYTES)


def test_exe_suffix_rejected(client, student):
    """用例②：exe 后缀不在白名单 → 422 + 错误码 3002（含视频等一律拒绝）。"""
    r = _upload(client, student["headers"], "virus.exe",
                b"MZ" + b"0" * 32, "application/octet-stream")
    assert r.status_code == 422, r.text
    assert r.json()["code"] == 3002
    # 明确话术：不得静默接受，也不得返回模糊的 500
    assert "不支持" in r.json()["message"]


def test_oversize_document_rejected(client, student):
    """用例③：20MB+1 字节的假文档 → 422（文档类上限 20MB）。"""
    big = b"0" * (20 * 1024 * 1024 + 1)
    r = _upload(client, student["headers"], "big.txt", big, "text/plain")
    assert r.status_code == 422, r.text


def test_foreign_attachment_404(client, student, student_b):
    """用例④：学生 A 访问学生 B 的附件 → 404/2003（越权与不存在同话术）。"""
    r = _upload(client, student_b["headers"], "b.png", PNG_BYTES, "image/png")
    assert r.status_code == 200, r.text
    att_id = r.json()["data"]["attachment_id"]

    r2 = client.get(f"/api/v1/uploads/{att_id}", headers=student["headers"])
    assert r2.status_code == 404, r2.text
    assert r2.json()["code"] == 2003


def test_quota_exceeded_rejected(client, student, monkeypatch):
    """用例⑤：总配额 100MB —— mock 已用量打满后上传 → 422/3001。"""
    # mock 仓储层「已用字节数」：避免真实上传 100MB 文件（慢且无意义）
    monkeypatch.setattr(uploads_mod.AttachmentRepo, "total_size",
                        staticmethod(lambda db, sid: 100 * 1024 * 1024))
    r = _upload(client, student["headers"], "a.png", PNG_BYTES, "image/png")
    assert r.status_code == 422, r.text
    assert r.json()["code"] == 3001
    assert "配额" in r.json()["message"]


def test_attachment_count_limit_rejected(client, student, monkeypatch):
    """用例⑥：附件数上限 50 个 —— mock 已有 50 个 → 422/3001。"""
    monkeypatch.setattr(uploads_mod.AttachmentRepo, "count_by_student",
                        staticmethod(lambda db, sid: 50))
    r = _upload(client, student["headers"], "a.png", PNG_BYTES, "image/png")
    assert r.status_code == 422, r.text
    assert r.json()["code"] == 3001


# ------------------------------------------------------------------ 2. 文档解析
def _minimal_pdf(text: str) -> bytes:
    """手工构造只含一行文本的最小合法 PDF（无需重依赖）。

    结构：catalog / pages / page / content stream / font 五个对象 + xref。
    已验证 pypdf 可对其 extract_text 提取出文本。
    """
    stream = f"BT /F1 24 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
         b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>"),
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n"
        + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, start=1):
        offsets.append(buf.tell())
        buf.write(f"{i} 0 obj\n".encode() + o + b"\nendobj\n")
    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(objs) + 1}\n".encode())
    buf.write(b"0000000000 65535 f \n")
    for off in offsets:
        buf.write(f"{off:010d} 00000 n \n".encode())
    buf.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\n"
              f"startxref\n{xref_pos}\n%%EOF".encode())
    return buf.getvalue()


def _docx_bytes(text: str) -> bytes:
    """用 python-docx 现场生成一个只含一段文字的 docx 字节流。"""
    from docx import Document
    buf = io.BytesIO()
    doc = Document()
    doc.add_paragraph(text)
    doc.save(buf)
    return buf.getvalue()


def test_extract_text_pdf(tmp_path):
    """pdf → pypdf 逐页提取，能拿到正文内容。"""
    p = tmp_path / "doc.pdf"
    p.write_bytes(_minimal_pdf("Hello PDF parse test"))
    text = extract_text(p, "application/pdf", "doc.pdf")
    assert "Hello PDF parse test" in text


def test_extract_text_docx(tmp_path):
    """docx → python-docx 段落拼接，能拿到正文内容。"""
    p = tmp_path / "doc.docx"
    p.write_bytes(_docx_bytes("第一章：函数的定义与调用"))
    text = extract_text(p, "", "doc.docx")
    assert "第一章：函数的定义与调用" in text


def test_extract_text_txt(tmp_path):
    """txt/md/csv/json → utf-8 直读。"""
    p = tmp_path / "notes.md"
    p.write_text("# 标题\n\n正文内容", encoding="utf-8")
    text = extract_text(p, "text/markdown", "notes.md")
    assert "# 标题" in text and "正文内容" in text


def test_extract_text_truncates_long_document(tmp_path):
    """超长文本统一截断到 8000 字 + 尾部标记（防上下文爆炸）。"""
    p = tmp_path / "long.txt"
    p.write_text("字" * (MAX_DOC_CHARS + 1000), encoding="utf-8")
    text = extract_text(p, "text/plain", "long.txt")
    # 截断后 = 8000 正文 + 截断标记（防止整篇 9000 字全部塞进提示词）
    assert len(text) == MAX_DOC_CHARS + len(TRUNCATE_SUFFIX)
    assert text.endswith(TRUNCATE_SUFFIX)


def test_extract_text_broken_pdf_raises_business_error(tmp_path):
    """解析失败（坏 PDF）→ 抛 3003 业务错误，绝不静默返回空串。"""
    from core.errors import AppError
    p = tmp_path / "broken.pdf"
    p.write_bytes(b"this is not a pdf at all")
    with pytest.raises(AppError):
        extract_text(p, "application/pdf", "broken.pdf")
