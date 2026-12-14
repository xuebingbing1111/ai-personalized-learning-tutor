"""软著申报源程序文档生成器。

职责：
    按中国版权保护中心的登记规范，将本项目源代码排版为申报用 Word 文档：
    - 规范要求：源程序不足 60 页时全部提交；超过 60 页时提交前 30 页 + 后 30 页；
      每页不少于 50 行（末页可不足）；页眉标注软件名称与版本号，并带页码。
    - 本项目业务代码约 8055 行（>3000 行），故自动截取「前 30 页 + 后 30 页」，
      中间省略处插入标注行，页数与行数由本脚本自动计算。

使用方式：
    /d/Anaconda/envs/my_env/python.exe scripts/gen_copyright_source.py

安全约束：
    - 仅收集白名单目录内的业务代码，tests/ 不属于软件运行主体不提交；
    - .env / data / docs / 密钥类文件一律排除，防止申报材料泄露敏感信息；
    - 生成后需人工再核一遍首尾页（脚本末尾会打印自查提示）。
"""
from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

# ---------- 常量配置 ----------
ROOT = Path(__file__).parent.parent            # 项目根目录
OUT = ROOT / "软著材料" / "源程序-AI个性化学习规划与辅导系统-V1.0.docx"
SOFT_NAME = "AI个性化学习规划与辅导系统"
SOFT_VER = "V1.0"

# 每页行数与页数上限（版权中心规范：每页 >=50 行；超过 60 页取前 30 + 后 30）
LINES_PER_PAGE = 50
MAX_PAGES = 60

# 收集白名单：按「入口 -> 基础层 -> 新功能端点 -> 模型层 -> 对话链 ->
# 记忆 -> 工具 -> 提示词 -> 模型层DTO -> 业务服务 -> 数据层 -> 接口层其余 ->
# 前端」排列。
# 排序依据：软著提交规范为「前 30 页 + 后 30 页」（本项目 8055 行超 3000 行上限，
# 自动截取），申请表「主要功能」明确写了图片文档上传与模型配置，
# 故把上传/文档解析/模型配置三个新功能文件提到序列最前，确保落入前 30 页
# 评审窗口（行数预算：app 68 + core 414 + uploads 121 + models 141 +
# file_parse 79 ≈ 823 行，加 llm 约 150 行 ≈ 973 行 < 1500 行，必然进前 30 页）。
# 合规依据：版权中心官方提示明文允许「前、后各连续 30 页可以按开发时间排序，
# 也可以按功能次序自定义排序」——本排序即官方认可的「按功能次序自定义排序」。
# (相对目录/文件, 是否递归)
INCLUDE = [
    ("app.py", False),                 # 入口：应用装配 + 安全启动
    ("core", True),                    # 基础层：配置/安全/异常/依赖注入
    ("api/v1/uploads.py", False),      # 上传端点（新功能，提前进前 30 页）
    ("api/v1/models.py", False),       # 模型配置端点（新功能，提前进前 30 页）
    ("services/file_parse.py", False), # 文档解析（新功能，提前进前 30 页）
    ("llm", True),                     # 模型工厂 + 自定义模型构造（含 extra_body 注入）
    ("chains", True),                  # 对话链：多模态消息构造 / 深度思考 / 联网搜索
    ("memory", True),
    ("tools", True),
    ("prompts", True),
    ("models", True),
    ("services", True),                # 其余业务服务（file_parse 已单独收集，自动去重）
    ("db", True),
    ("api/router.py", False),          # api 层其余：逐文件列出避免与上面单文件重复
    ("api/envelope.py", False),
    ("api/v1/auth.py", False),
    ("api/v1/conversations.py", False),
    ("api/v1/courses.py", False),
    ("api/v1/memory.py", False),
    ("api/v1/plans.py", False),
    ("api/v1/requirements.py", False),
    ("api/v1/students.py", False),
    ("api/v1/tasks.py", False),
    ("static", True),                  # 前端 SPA：工具行 / 附件交互
]
# 排除的名字模式：测试、脚本、缓存、数据库、文档、密钥模板
EXCLUDE_EXT = {".pyc", ".db", ".sql", ".md", ".txt", ".log"}
EXCLUDE_NAMES = {"__init__.py", "conftest.py", "schema.sql.sql"}


def collect_source_lines() -> list[str]:
    """收集全部业务源码行。

    白名单允许「目录递归」与「单文件」混合条目（如 api/v1/uploads.py 单列、
    services 目录整体递归），同一文件可能被两条条目覆盖；用已收集相对路径
    集合去重，保证总行数统计自洽（申报材料中的省略行数标注依赖该数字）。

    Returns:
        带文件分隔注释的源码行列表；每个文件开头插入一行
        `# ===== 文件: <相对路径> =====` 便于评审定位（注释行计入总行数）。
    """
    lines: list[str] = []
    seen: set[str] = set()                     # 已收集文件的相对路径，防重复包含
    for target, recursive in INCLUDE:
        path = ROOT / target
        # 单文件与目录两种收集方式
        files = (
            [p for p in path.rglob("*") if p.is_file()]
            if recursive and path.is_dir()
            else [path]
        )
        for f in sorted(files):
            # 过滤：扩展名黑名单、命名黑名单、隐藏目录（.idea 等）
            if f.suffix.lower() in EXCLUDE_EXT:
                continue
            if f.name in EXCLUDE_NAMES:
                continue
            if any(part.startswith(".") for part in f.relative_to(ROOT).parts):
                continue
            rel = f.relative_to(ROOT).as_posix()
            if rel in seen:
                continue                        # 去重：单文件条目已在递归目录中收集过
            seen.add(rel)
            try:
                content = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue  # 读不了的文件直接跳过，不让个别异常中断整体生成
            lines.append(f"# ========== 文件: {rel} ==========")
            lines.extend(content.splitlines())
            lines.append("")   # 文件之间空一行，增强可读性
    return lines


def build_doc(all_lines: list[str]) -> None:
    """将源码行排版为申报 docx。

    Args:
        all_lines: 收集到的全部源码行。
    """
    total = len(all_lines)
    max_lines = MAX_PAGES * LINES_PER_PAGE     # 60 页 = 3000 行

    # 截取策略：超过 3000 行 -> 前 1500 行 + 后 1500 行，中间插省略标注；
    # 标注行本身占 2 行，尾部相应少取 2 行，保证总页数恰好不超过 60 页
    if total > max_lines:
        head_n = (MAX_PAGES // 2) * LINES_PER_PAGE
        tail_n = max_lines - head_n - 2
        omit_note = f"# （中间省略 {total - max_lines} 行，符合前 30 页 + 后 30 页提交规范）"
        shown = all_lines[:head_n] + [omit_note, ""] + all_lines[-tail_n:]
    else:
        shown = all_lines                       # 不足 60 页全部提交

    doc = Document()

    # ---------- 页面设置：A4 + 窄边距，保证 50 行放得下一页 ----------
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.top_margin = sec.bottom_margin = Cm(2.0)
    sec.left_margin = sec.right_margin = Cm(2.0)

    # ---------- 页眉：软件名称 + 版本 + 自动页码（PAGE/NUMPAGES 字段） ----------
    header_p = sec.header.paragraphs[0]
    header_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = header_p.add_run(f"{SOFT_NAME} {SOFT_VER}    第 ")
    _add_field(header_p, "PAGE")               # 当前页码字段（Word 打开自动更新）
    header_p.add_run(" 页 共 ")
    _add_field(header_p, "NUMPAGES")           # 总页数字段
    header_p.add_run(" 页")
    for r in header_p.runs:
        r.font.size = Pt(9)
        r.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
        _set_cn_font(r, "宋体")

    # ---------- 正文：等宽字体逐行写入，每 50 行强制分页 ----------
    p = None
    for i, line in enumerate(shown):
        if i % LINES_PER_PAGE == 0:
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.0
        run = p.add_run(line if line.strip() else " ")   # 空行用空格占位保持行距
        run.font.size = Pt(7.5)                          # 小号等宽，一页 50 行不溢出
        run.font.name = "Consolas"
        _set_cn_font(run, "宋体")                         # 中英混排：西文 Consolas 中文宋体
        # 每 50 行（且不是最后一段）插入分页符
        if (i + 1) % LINES_PER_PAGE == 0 and i + 1 < len(shown):
            run.add_break(WD_BREAK.PAGE)

    doc.save(OUT)
    pages = (len(shown) + LINES_PER_PAGE - 1) // LINES_PER_PAGE
    print(f"已生成: {OUT}")
    print(f"源码总行数: {total} ｜ 提交行数: {len(shown)} ｜ 页数: {pages}")
    print("自查提示：请打开文档确认 ① 首页为入口代码 ② 末页含接口/前端收尾 ③ 页眉页码正常")


def _add_field(paragraph, field_code: str) -> None:
    """向段落插入 Word 域代码（如 PAGE / NUMPAGES），实现自动页码。

    Args:
        paragraph: 目标段落。
        field_code: 域代码名，"PAGE" 或 "NUMPAGES"。
    """
    run = paragraph.add_run()
    fld = run._element.makeelement(qn("w:fldSimple"), {qn("w:instr"): f" {field_code} "})
    inner = fld.makeelement(qn("w:r"), {})
    t = inner.makeelement(qn("w:t"), {})
    t.text = "1"                                 # 占位文本，Word 打开后自动刷新
    inner.append(t)
    fld.append(inner)
    run._element.addnext(fld)


def _set_cn_font(run, cn_font: str) -> None:
    """设置中文East-Asian字体（python-docx 的 font.name 只作用于西文）。

    Args:
        run: 文本运行对象。
        cn_font: 中文字体名，如 "宋体"。
    """
    # get_or_add：新 run 可能尚无 rPr/rFonts 节点，不能直接取属性链
    r_pr = run._element.get_or_add_rPr()
    r_fonts = r_pr.get_or_add_rFonts()
    r_fonts.set(qn("w:eastAsia"), cn_font)


if __name__ == "__main__":
    lines = collect_source_lines()
    if not lines:
        raise SystemExit("未收集到源码，请检查 INCLUDE 白名单配置")
    build_doc(lines)
