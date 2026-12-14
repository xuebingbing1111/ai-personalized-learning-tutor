"""文档解析服务（PLAN_对话能力升级 A03）。

把用户上传的文档附件（pdf/docx/txt/md/csv/json）提取为纯文本，供 chat 链
以 <document> 数据块并入 user 消息（沿用 M1 防注入约定：转义由调用方做）。

设计约束：
- 统一截断 8000 字：文档正文过长会把对话上下文撑爆（token 成本 + 模型
  有效注意力下降），截断后加尾部标记告知模型「内容不完整」；
- 解析失败抛业务错误（3003 文档解析失败），【绝不静默返回空串】——
  否则模型会以为用户发了一篇空文档，答复驴唇不对马嘴，且用户无从排查。
"""
from __future__ import annotations

from pathlib import Path

from core.errors import DocumentParseError

# 正文统一截断上限（字符数）：防上下文爆炸——8000 字约 4~8k token，
# 叠加系统提示词/记忆/历史后仍在主流模型上下文的安全区间内
MAX_DOC_CHARS = 8000
TRUNCATE_SUFFIX = "…[文档过长已截断]"


def extract_text(path: Path, mime: str, filename: str) -> str:
    """从文档文件提取纯文本（统一截断到 MAX_DOC_CHARS）。

    Args:
        path: 服务端文件绝对/相对路径。
        mime: 附件 MIME 类型（辅助判断；以后缀名为准，mime 兜底）。
        filename: 原始文件名（用于错误话术与后缀判断）。

    Returns:
        提取的文本（超长时截断并带 TRUNCATE_SUFFIX 尾部标记）。

    Raises:
        DocumentParseError：文件不存在 / 格式损坏 / 解析库报错（3003）。
    """
    suffix = Path(filename or "").suffix.lower().lstrip(".")
    try:
        if suffix == "pdf" or mime == "application/pdf":
            text = _extract_pdf(path)
        elif suffix == "docx":
            text = _extract_docx(path)
        else:
            # txt/md/csv/json 及其它白名单文本类：utf-8 直读。
            # errors="replace"：容忍二进制噪声字节（坏字节替换为 U+FFFD），
            # 不因个别字节直接判 3003（文本类文件解析几乎不会失败）
            text = path.read_text(encoding="utf-8", errors="replace")
    except DocumentParseError:
        raise                      # 已是业务错误，原样上抛（不二次包装）
    except FileNotFoundError as exc:
        raise DocumentParseError(
            f"文档文件已丢失（{filename}），请重新上传后再发送") from exc
    except Exception as exc:       # noqa: BLE001 —— 任何解析库异常统一转业务错误
        raise DocumentParseError(
            f"文档解析失败（{filename}）：文件可能已损坏或格式不符，"
            "请确认后重新上传") from exc

    text = text.strip()
    # 统一截断：为什么放在最后——pdf/docx/text 三条路径共用同一上限，
    # 单点维护；截断标记让模型知道后续内容被省略，不会臆造结尾
    if len(text) > MAX_DOC_CHARS:
        text = text[:MAX_DOC_CHARS] + TRUNCATE_SUFFIX
    return text


def _extract_pdf(path: Path) -> str:
    """pdf → pypdf 逐页提取（页间以换行拼接）。"""
    from pypdf import PdfReader
    reader = PdfReader(str(path))
    # extract_text 可能对扫描件/无文本层页返回 None/空串，统一归一为空
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _extract_docx(path: Path) -> str:
    """docx → python-docx 段落拼接（仅正文段落，不含表格内文本——最小实现）。"""
    from docx import Document
    doc = Document(str(path))
    return "\n".join(p.text for p in doc.paragraphs)
