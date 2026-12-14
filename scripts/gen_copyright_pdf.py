"""软著申报材料 PDF 生成器（绕过卡死的 Word COM）。

职责：
    版权中心要求上传 PDF；本机 Word COM 的 ExportAsFixedFormat 会挂起，
    故用 reportlab 直接从既有 docx 读取文本、从截图目录读取图片重排生成 PDF：
      - 源程序：用 canvas 逐行绘制，严格 60 页 × 每页 50 行 + 页眉页码；
      - 用户手册：13 章正文 + 按 manual_images.json 顺序在对应操作步骤后
        插入截图与中文图注 + 页眉页码（不再末尾统一附图）。

使用方式：
    /d/Anaconda/envs/my_env/python.exe scripts/gen_copyright_pdf.py

字体：中文宋体(simsun.ttc)/微软雅黑(msyh.ttc)，代码 consola.ttf。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from docx import Document
from PIL import Image as PILImage
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import (BaseDocTemplate, Frame, Image, KeepTogether,
                                PageTemplate, Paragraph, Spacer)

# ---------- 路径与常量 ----------
ROOT = Path(__file__).parent.parent
MAT = ROOT / "软著材料"
SHOTS = MAT / "截图"
SOFT = "AI个性化学习规划与辅导系统"
SOURCE_DOCX = MAT / "源程序-AI个性化学习规划与辅导系统-V1.0.docx"
SOURCE_PDF = MAT / "源程序-AI个性化学习规划与辅导系统-V1.0.pdf"
MANUAL_DOCX = MAT / "AI个性化学习规划与辅导系统-用户操作手册-V1.0.docx"
MANUAL_PDF = MAT / "AI个性化学习规划与辅导系统-用户操作手册-V1.0.pdf"
# gen_copyright_manual.py 同步输出的插图清单，决定 PDF 中图片的位置/顺序/图注
MANUAL_IMAGES_JSON = MAT / "manual_images.json"

# 源程序排版参数（版权中心硬规范：每页不少于 50 行）
LINES_PER_PAGE = 50
LEFT_RIGHT_MARGIN_CM = 2.0
TOP_MARGIN_CM = 1.8
LINE_LEADING_PT = 11.0
BODY_FONT_PT = 7.5
LONG_LINE_FONT_PT = 6.5
LONG_LINE_CHARS = 110
# 空行占位符：普通空格在 PDF 文本提取时会被丢弃，用不换行空格保证行数可校验
BLANK_LINE_PLACEHOLDER = "\u00a0"

# DrawingML 的 a:blip 元素：docx 中插图段落的标志
BLIP_XPATH = ".//{http://schemas.openxmlformats.org/drawingml/2006/main}blip"

# 注册中文字体（TTC 需指定 subfontIndex；第 0 个即宋体/雅黑主字库）
pdfmetrics.registerFont(TTFont("SimSun", r"C:\Windows\Fonts\simsun.ttc", subfontIndex=0))
pdfmetrics.registerFont(TTFont("MSYH", r"C:\Windows\Fonts\msyh.ttc", subfontIndex=0))
pdfmetrics.registerFont(TTFont("Consola", r"C:\Windows\Fonts\consola.ttf"))


def _header_footer(canvas, doc):
    """每页页眉写软件名+版本+页码（reportlab platypus 用 canvas 回调实现）。

    Args:
        canvas: reportlab PDF canvas。
        doc: 当前文档模板对象（doc.page 为当前页码）。
    """
    canvas.saveState()
    canvas.setFont("SimSun", 8)
    canvas.setFillGray(0.35)
    canvas.drawCentredString(A4[0] / 2, A4[1] - 1.2 * cm,
                             f"{SOFT} V1.0    第 {doc.page} 页")
    canvas.restoreState()


def _template(out: Path, margin_left: float, margin_right: float,
              top_cm: float = 1.5, bottom_cm: float = 1.3,
              title: str | None = None, author: str | None = None):
    """创建带页眉页码的 A4 文档模板。

    手册紧凑排版要求尽量大的版心：A4 高 841.9pt，上下边距收紧后
    版心高度约 762pt，按 10.5pt 行距可容纳约 72 行，满足「每页 ≥50 行」
    规范并留出插图空间。

    Args:
        out: 输出 PDF 路径。
        margin_left: 左边距（cm）。
        margin_right: 右边距（cm）。
        top_cm: 上边距（cm），默认 1.5。
        bottom_cm: 下边距（cm），默认 1.3。
        title: PDF 元数据标题（文档信息），None 不设置。
        author: PDF 元数据作者（著作权人署名），None 不设置。

    Returns:
        BaseDocTemplate 实例。
    """
    kwargs: dict = {}
    if title:
        kwargs["title"] = title
    if author:
        kwargs["author"] = author
    pdf = BaseDocTemplate(str(out), pagesize=A4,
                         leftMargin=margin_left * cm, rightMargin=margin_right * cm,
                         topMargin=top_cm * cm, bottomMargin=bottom_cm * cm,
                         **kwargs)
    frame = Frame(pdf.leftMargin, pdf.bottomMargin, pdf.width, pdf.height, id="main")
    pdf.addPageTemplates([PageTemplate(id="main", frames=[frame],
                                       onPage=_header_footer)])
    return pdf


def _has_cjk(text: str) -> bool:
    """判断字符串是否含 CJK 汉字（决定用宋体还是等宽 Consola）。

    Args:
        text: 待判断文本。

    Returns:
        含汉字返回 True，否则 False。
    """
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def _safe_code_line(line: str) -> str:
    """清理字体缺字字符，保留源码原文（含 HTML 标签，canvas 不做 XML 解析）。

    Args:
        line: 原始源码行。

    Returns:
        可直接交给 canvas.drawString 的文本。
    """
    # 制表符用四空格展开，避免字体把 \t 当作控制字符丢弃
    text = line.replace("\t", "    ")
    return "".join(
        ch for ch in text
        if ord(ch) <= 0xFFFF                                   # 剔除 emoji 等非 BMP 字符
        and ("\u4e00" <= ch <= "\u9fff"                        # CJK 汉字
             or 0x20 <= ord(ch) < 0x2000                       # 常规 ASCII / 拉丁标点
             or ch in "，。：；、（）「」《》——？！…·“”‘’【】")
    )


def _escape_platypus(text: str) -> str:
    """转义 platypus Paragraph 的 XML 特殊字符并剔除非 BMP 字符。

    Args:
        text: 原始段落文本。

    Returns:
        可安全交给 Paragraph 的文本。
    """
    safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return "".join(ch for ch in safe if ord(ch) <= 0xFFFF)


def _draw_source_header(c: pdfcanvas.Canvas, page_no: int) -> None:
    """在 canvas 上手绘源程序 PDF 页眉（与 docx 页眉结构一致）。

    Args:
        c: reportlab canvas 对象。
        page_no: 从 1 开始的页码。
    """
    c.saveState()
    c.setFont("SimSun", 8)
    c.setFillGray(0.35)
    c.drawCentredString(A4[0] / 2.0, A4[1] - 1.2 * cm,
                        f"{SOFT} V1.0    第 {page_no} 页")
    c.restoreState()


def build_source_pdf() -> Path:
    """从源程序 docx 逐 run 读取源码，用 canvas 精确绘制 60 页 × 每页 50 行。

    原先使用 Paragraph 渲染会丢弃空格占位空行、并自动折行，导致每页仅 33-55 行，
    不满足版权中心「每页不少于 50 行」规范。改为 canvas.drawString 逐行绘制：
    每个 run 即一行，固定行距递减 y，满 50 行显式 showPage，行数完全可控。

    Returns:
        生成的 PDF 路径。
    """
    docx = Document(SOURCE_DOCX)
    # 源程序 docx 中每个段落含 50 个 run，每个 run 就是一行；p.text 会把它们串联，
    # 必须逐个 run 取文本才能还原 50 行/页结构（共 60×50 = 3000 行）。
    lines: list[str] = [
        run.text for paragraph in docx.paragraphs for run in paragraph.runs
    ]

    c = pdfcanvas.Canvas(str(SOURCE_PDF), pagesize=A4, pageCompression=1)
    c.setTitle(f"{SOFT} V1.0 源程序")
    c.setAuthor("薛冰冰")
    start_y = A4[1] - TOP_MARGIN_CM * cm
    x = LEFT_RIGHT_MARGIN_CM * cm

    for index, raw_line in enumerate(lines):
        if index % LINES_PER_PAGE == 0:
            # 首页不翻页；之后每满 50 行新开一页，最后一页画完直接 save 不产生空白页
            if index:
                c.showPage()
            _draw_source_header(c, index // LINES_PER_PAGE + 1)

        safe = _safe_code_line(raw_line)
        if not safe.strip():
            # 空行必须留下可提取的字符，否则 PDF 文本行数不足 50（版权中心卡这个）
            safe = BLANK_LINE_PLACEHOLDER

        # 超长行降到 6.5pt 而不是折行，折行会破坏「一行业务代码一行 PDF 文本」的对应关系
        font_size = LONG_LINE_FONT_PT if len(safe) > LONG_LINE_CHARS else BODY_FONT_PT
        font_name = "SimSun" if _has_cjk(safe) else "Consola"
        # 兜底：极少数超长行即使降到 6.5pt 仍会超出 A4 版心被裁切；
        # 按比例再缩字号（绝不折行），保证一行业务代码始终对应一行 PDF 文本。
        max_width = A4[0] - 2 * LEFT_RIGHT_MARGIN_CM * cm
        line_width = pdfmetrics.stringWidth(safe, font_name, font_size)
        if line_width > max_width:
            font_size = max(4.0, font_size * max_width / line_width)
        y = start_y - (index % LINES_PER_PAGE) * LINE_LEADING_PT
        c.setFont(font_name, font_size)
        c.setFillGray(0)
        c.drawString(x, y, safe)

    c.save()
    expected_pages = (len(lines) + LINES_PER_PAGE - 1) // LINES_PER_PAGE
    print(f"源程序 PDF: {SOURCE_PDF} ({SOURCE_PDF.stat().st_size} bytes, "
          f"{len(lines)} 行 / {expected_pages} 页)")
    return SOURCE_PDF


def build_manual_pdf() -> Path:
    """从操作手册 docx 读取正文，按图片清单在对应位置插图，生成 PDF。

    官网要求文档「每页不少于 50 行」，本函数以紧凑排版达标：
      - 正文 9pt / 行距 10.5pt（版心约 762pt，可容约 72 行）；
      - 标题 12pt，压缩段前段后间距；
      - 插图宽度从 15.5cm 缩至 7cm（等比高约 4cm，约 11 行版面），
        图片不再独占版心，与文字同页穿插。
    正文内容量由 gen_copyright_manual.py 保证（正文 26000 字），
    内容 + 排版双因素下每页视觉行数经 pymupdf 实测全部 ≥50
    （验收基准即官方提示「每页不少于 50 行」，实测脚本见
    scripts/verify_copyright_materials.py）。

    读取 gen_copyright_manual.py 同步输出的 manual_images.json，遍历 docx 段落：
    遇到含 a:blip 的插图段落时，按顺序取一项清单，插入截图及中文图注；
    docx 中紧随图片后的图注段落跳过（已由 JSON caption 渲染，避免重复）。

    Returns:
        生成的 PDF 路径。
    """
    docx = Document(MANUAL_DOCX)
    if not MANUAL_IMAGES_JSON.exists():
        raise FileNotFoundError(
            f"缺少插图清单 {MANUAL_IMAGES_JSON}，请先运行 gen_copyright_manual.py"
        )
    # 清单由手册生成器按 CHAPTERS 顺序输出，是图片位置/图注的唯一来源
    manifest: list[dict] = json.loads(MANUAL_IMAGES_JSON.read_text(encoding="utf-8"))
    # PDF 元数据：标题与作者与申请表著作权人署名一致
    pdf = _template(MANUAL_PDF, 2.2, 2.2,
                    title=f"{SOFT} 用户操作手册 V1.0", author="薛冰冰")

    # 紧凑排版参数：版权中心要求每页 ≥50 行，9pt/10.5pt 版心可容约 72 行
    styles = getSampleStyleSheet()
    heading = ParagraphStyle("heading", parent=styles["Heading2"], fontName="MSYH",
                             fontSize=12, leading=14, spaceBefore=3, spaceAfter=1)
    body = ParagraphStyle("body", parent=styles["BodyText"], fontName="SimSun",
                          fontSize=9, leading=10.5, spaceAfter=0.5)
    cover = ParagraphStyle("cover", parent=body, fontName="MSYH", fontSize=22,
                           leading=28, alignment=TA_CENTER, textColor="#5B5FF2")
    caption = ParagraphStyle("caption", parent=body, fontSize=8,
                             alignment=TA_CENTER, textColor="#777777")
    # 图片统一 7cm 宽（等比高约 4cm ≈ 11 行版面），缩小以减少
    # KeepTogether 换页造成的版面空隙，保证每页 ≥50 行
    IMG_WIDTH_PT = 7.0 * cm

    story = []
    img_index = 0
    inserted = 0
    pending_caption: str | None = None
    for p in docx.paragraphs:
        # 图片段：docx 用 a:blip 表示内嵌图片，其 p.text 为空
        if p._element.findall(BLIP_XPATH):
            if img_index >= len(manifest):
                continue  # 清单耗尽：不再按目录扫描插图，保证不引入重复登录页
            item = manifest[img_index]
            img_index += 1
            img_path = SHOTS / item["filename"]
            if not img_path.exists():
                story.append(Paragraph(
                    f"【缺图：{item['filename']}】", body))
                continue
            with PILImage.open(img_path) as im:
                w, hgt = im.size
            story.append(KeepTogether([
                Image(str(img_path), width=IMG_WIDTH_PT,
                      height=IMG_WIDTH_PT * hgt / w),
                Paragraph(_escape_platypus(item["caption"]), caption),
                Spacer(1, 2),
            ]))
            inserted += 1
            # docx 里图片后紧跟同文字图注段，标记后跳过，避免 PDF 出现两条图注
            pending_caption = item["caption"]
            continue

        text = p.text.strip()
        if not text:
            continue
        if pending_caption is not None:
            if text == pending_caption:
                pending_caption = None
                continue  # 图注已由 JSON caption 渲染，跳过 docx 中的重复段落
            pending_caption = None

        safe = _escape_platypus(text)
        if text in (SOFT, "用 户 操 作 手 册"):
            # 封面标题不加多余空隙：封面页后续正文紧随其后填满首页
            story.append(Paragraph(safe, cover))
        elif re.match(r"^\d+(\.\d+)*\s", text) or text.startswith("Q"):
            story.append(Paragraph(safe, heading))
        else:
            story.append(Paragraph(safe, body))

    pdf.build(story)
    print(f"操作手册 PDF: {MANUAL_PDF} ({MANUAL_PDF.stat().st_size} bytes, "
          f"正文插图 {inserted} 张 / 清单 {len(manifest)} 项)")
    return MANUAL_PDF


if __name__ == "__main__":
    build_source_pdf()
    build_manual_pdf()
