"""软著材料验证脚本（提交前自检，一次性工具）。

验证项：
1. 源程序 PDF：60 页、每页 50 行、新功能代码可检索、省略标注自洽、敏感信息 0 命中；
2. 手册 PDF：逐页视觉行数 ≥50（图片按版面高度折算行数）、页数 ≤60、
   12 图 12 中文图注、无预览图混入、元数据作者、封面署名、敏感信息 0 命中；
3. manual_images.json 与手册 PDF 内嵌图片一一对应。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import fitz  # pymupdf

ROOT = Path(__file__).parent.parent
MAT = ROOT / "软著材料"
SRC = MAT / "源程序-AI个性化学习规划与辅导系统-V1.0.pdf"
MAN = MAT / "AI个性化学习规划与辅导系统-用户操作手册-V1.0.pdf"
IMG_MANIFEST = MAT / "manual_images.json"
LINE_LEADING = 10.5          # 与 gen_copyright_pdf.py 手册正文行距一致
IMG_FOLD_MIN_LINES = 0       # 图片按实际高度/行距折算，不设下限


def verify_source_pdf() -> bool:
    """验证源程序 PDF 各项要求。

    Returns:
        全部通过返回 True。
    """
    doc = fitz.open(SRC)
    ok = True
    print(f"[源程序] 页数: {doc.page_count}")
    ok &= doc.page_count == 60

    # 每页行数（文本行计数）
    bad_pages = []
    for i, page in enumerate(doc):
        n_lines = len(page.get_text("dict").get("blocks", [])) and sum(
            len(b.get("lines", [])) for b in page.get_text("dict")["blocks"])
        if n_lines < 50:
            bad_pages.append((i + 1, n_lines))
    print(f"[源程序] 每页行数 <50 的页: {bad_pages if bad_pages else '无'}")
    ok &= not bad_pages

    # 新功能代码必须可检索（申请表主要功能与源程序对应）
    full_text = "".join(page.get_text() for page in doc)
    for kw in ("IMAGE_EXTS", "AttachmentRepo", "extract_text", "api/v1/uploads",
               "file_parse", "ModelConfig"):
        hit = kw in full_text
        print(f"[源程序] 检索 {kw}: {'命中' if hit else '未命中!!'}")
        ok &= hit

    # 第 31 页省略标注自洽：8055 - 3000 = 5055
    p31 = doc[30].get_text()
    m = re.search(r"中间省略 (\d+) 行", p31)
    omit = int(m.group(1)) if m else -1
    print(f"[源程序] 第31页省略标注: {omit}（期望 5055，8055-3000）")
    ok &= omit == 8055 - 3000

    # 敏感信息扫描：sk- 后跟长随机串才算真实 Key（避免误报 task-filter 等）；
    # api_key= 为代码标识符（Python 关键字参数），单独出现不构成敏感信息
    sensitive = [pat for pat in (r"sk-[A-Za-z0-9]{16,}", r"BEGIN PRIVATE KEY",
                                 r"AIza[A-Za-z0-9_\-]{20,}")
                 if re.search(pat, full_text)]
    print(f"[源程序] 敏感信息命中: {sensitive if sensitive else '无'}")
    ok &= not sensitive
    doc.close()
    return ok


def verify_manual_pdf() -> bool:
    """验证手册 PDF 各项要求。

    Returns:
        全部通过返回 True。
    """
    doc = fitz.open(MAN)
    ok = True
    print(f"[手册] 页数: {doc.page_count}（要求 ≤60）")
    ok &= doc.page_count <= 60

    # 逐页视觉行数 = 文本行数 + 图片高度折算行数
    per_page: list[int] = []
    for page in doc:
        d = page.get_text("dict")
        n = sum(len(b.get("lines", [])) for b in d["blocks"] if b["type"] == 0)
        for b in d["blocks"]:
            if b["type"] == 1:  # 图片块：高度折算为等量文字行
                n += max(1, round(b["bbox"][3] - b["bbox"][1]) / LINE_LEADING)
        per_page.append(int(round(n)))
    short = [(i + 1, n) for i, n in enumerate(per_page) if n < 50]
    print(f"[手册] 每页视觉行数: {per_page}")
    print(f"[手册] 行数 <50 的页: {short if short else '无'}")
    ok &= not short

    # 图片数量与图注
    n_imgs = sum(1 for page in doc for b in page.get_text("dict")["blocks"]
                 if b["type"] == 1)
    full_text = "".join(page.get_text() for page in doc)
    captions = re.findall(r"图 \d+-\d+ [^\n]+", full_text)
    print(f"[手册] 内嵌图片数: {n_imgs}（期望 12）")
    print(f"[手册] 中文图注数: {len(captions)}（期望 12）")
    ok &= n_imgs == 12 and len(captions) == 12

    # 无历史预览图混入
    has_preview = "_preview_login" in full_text
    print(f"[手册] _preview_login 混入: {'有!!' if has_preview else '无'}")
    ok &= not has_preview

    # 元数据与封面署名
    meta = doc.metadata
    print(f"[手册] 元数据 title: {meta.get('title')!r} / author: {meta.get('author')!r}")
    ok &= meta.get("author") == "薛冰冰"
    ok &= "用户操作手册" in (meta.get("title") or "")
    cover_ok = "著作权人：薛冰冰" in doc[0].get_text()
    print(f"[手册] 封面署名「著作权人：薛冰冰」: {'命中' if cover_ok else '未命中!!'}")
    ok &= cover_ok

    # 软件全称与版本（与申请表一致性抽查）
    name_ok = "AI个性化学习规划与辅导系统" in full_text and "V1.0" in doc[0].get_text()
    print(f"[手册] 软件全称/版本: {'一致' if name_ok else '不一致!!'}")
    ok &= name_ok

    # 敏感信息（同源程序的误报规避规则）
    sensitive = [pat for pat in (r"sk-[A-Za-z0-9]{16,}", r"BEGIN PRIVATE KEY",
                                 r"AIza[A-Za-z0-9_\-]{20,}")
                 if re.search(pat, full_text)]
    print(f"[手册] 敏感信息命中: {sensitive if sensitive else '无'}")
    ok &= not sensitive
    doc.close()

    # manual_images.json 与 PDF 图片数量对应
    manifest = json.loads(IMG_MANIFEST.read_text(encoding="utf-8"))
    print(f"[清单] manual_images.json 项数: {len(manifest)}（期望 12，与 PDF 图片 1:1）")
    ok &= len(manifest) == n_imgs == 12
    return ok


if __name__ == "__main__":
    r1 = verify_source_pdf()
    r2 = verify_manual_pdf()
    print("\n===== 验证结论 =====")
    print(f"源程序 PDF: {'PASS' if r1 else 'FAIL'}")
    print(f"手册 PDF:   {'PASS' if r2 else 'FAIL'}")
    print(f"总体: {'IS_PASS: YES' if (r1 and r2) else 'IS_PASS: NO'}")
