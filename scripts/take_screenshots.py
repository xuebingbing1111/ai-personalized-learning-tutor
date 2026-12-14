"""软著材料截图工具：自动化截取系统全部核心界面。

职责：
    用 Playwright 驱动无头 Chrome，完成「注册 -> 登录 -> 遍历 7 个功能页」
    的完整用户流程，并对每个界面截图，保存到 软著材料/截图/ 目录，
    作为《用户操作手册》的配图与软著申报材料。

    M10（AI 导师界面升级）新增 2 张 AI 导师页截图：
    - 03b_模型管理：点击「管理模型」按钮，截取模型管理弹窗打开瞬间；
    - 03c_会话对话：点击「＋ 新会话」，截取会话态（消息流 + 底部输入行）。
    03_AI导师 本身即空态截图：新注册账号天然无会话，直接呈现
    「欢迎语 + 悬浮输入卡片 + 快捷胶囊 + 顶部模型工具栏」的百炼式布局。

    A08~A10（对话能力升级·前端批）新增 1 张：
    - 03d_工具行与附件：会话态底部工具行（＋上传 / 深度思考 / 联网搜索），
      并展开「＋」上传菜单，呈现「上传图片 ≤10MB / 上传文档 ≤20MB」两项。
      人工验证路径（脚本不做真实上传，避免依赖测试文件与白名单边界）：
      点 ＋ → 选图片/文档 → 观察「上传中/成功」toast 与预览 chips（可 ✕ 移除）→
      发送后用户气泡出现附件 pill 与「深度思考·x」「联网」标签；
      不支持能力的模型（如 DeepSeek 纯文本）会得到 4006/4007/4008 的明确 toast 提示。

使用方式：
    /d/Anaconda/envs/my_env/python.exe scripts/take_screenshots.py

约束：
    - 截图前必须确保服务已启动在 http://127.0.0.1:8000
    - 每次运行使用带时间戳的测试账号，幂等可重复执行
    - 概览/任务/进度等页面为纯本地数据，不消耗 LLM 调用；
      AI 导师页仅截图与创建空会话，不发送消息，因此全程零模型费用
"""
from __future__ import annotations

import time
from pathlib import Path

from playwright.sync_api import sync_playwright

# ---------- 常量配置 ----------
BASE_URL = "http://127.0.0.1:8000"          # 服务地址（启动服务后再运行本脚本）
OUT_DIR = Path(__file__).parent.parent / "软著材料" / "截图"   # 截图输出目录
# 测试账号：带时间戳后缀保证重复运行不冲突（用户名唯一约束）
TS = time.strftime("%H%M%S")
USERNAME = f"shot_user_{TS}"
PASSWORD = "shot123456"

# 要遍历的导航页：data-view 属性值 -> 截图文件名（序号即操作手册章节顺序）
VIEWS = [
    ("overview", "02_概览"),
    ("chat", "03_AI导师"),
    ("plan", "04_学习计划"),
    ("tasks", "05_我的任务"),
    ("progress", "06_学习进度"),
    ("memory", "07_长期记忆"),
    ("courses", "08_课程库"),
]


def shot(page, name: str) -> None:
    """对当前页面截图并保存。

    Args:
        page: Playwright 页面对象（已设置 1440x900 视口）。
        name: 截图文件名（不含扩展名），如 "02_概览"。
    """
    page.screenshot(path=str(OUT_DIR / f"{name}.png"), full_page=False)
    print(f"  已截图: {name}.png")


def shot_chat_extra(page) -> None:
    """补拍 AI 导师页升级截图（M10 + A08~A10）：模型管理弹窗 + 会话态 + 工具行菜单。

    前置：当前已停留在 AI 导师页空态（03_AI导师 已截）。
    Args:
        page: Playwright 页面对象。
    无返回值；新增 03b_模型管理.png、03c_会话对话.png 与 03d_工具行与附件.png 三张。
    """
    # 03b：打开模型管理弹窗，截弹窗打开瞬间（新账号无配置 → 空列表提示）
    page.click("#model-manage-btn")
    page.wait_for_timeout(600)      # 等弹窗渲染与配置列表请求返回
    shot(page, "03b_模型管理")
    # 关闭弹窗，避免遮挡后续操作（复用弹窗底部「关闭」按钮）
    page.click("#modal-box .modal-close-row .btn")
    page.wait_for_timeout(300)

    # 03c：点击「＋ 新会话」进入会话态（消息流 + 底部输入行；不发送消息）
    page.click("#new-chat-btn")
    page.wait_for_timeout(700)      # 等会话创建请求与视图切换
    shot(page, "03c_会话对话")

    # 03d（A08~A10）：会话态底部工具行特写 + 「＋」上传菜单展开态。
    # 说明：不真实上传文件——真实上传需构造白名单内文件并消耗存储配额，
    # 界面素材只需展示工具行三控件与菜单项（限额提示），上传链路走人工验证。
    page.click('#session-tools [data-tool="plus"]')
    page.wait_for_timeout(300)      # 等浮层菜单展开动画
    shot(page, "03d_工具行与附件")
    print("AI 导师页附加截图（模型管理 / 会话态 / 工具行与附件）完成")


def main() -> None:
    """执行完整截图流程：注册 -> 登录 -> 逐页截图。

    无返回值；截图失败时抛出异常并由外层捕获打印，便于排查。
    """
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        # 无头模式启动；channel="chrome" 复用本机已安装的 Chrome，
        # 避免下载 Playwright 自带的 Chromium（网络受限时很慢）
        browser = p.chromium.launch(headless=True, channel="chrome")
        page = browser.new_page(viewport={"width": 1440, "height": 900})

        # ---------- 第 1 步：登录页截图（注册 Tab 也顺带截取） ----------
        page.goto(BASE_URL, wait_until="networkidle")
        page.wait_for_selector("#auth-view", state="visible")
        shot(page, "01_登录")
        # 切到注册 Tab，截注册界面（操作手册需要展示注册流程）
        page.click('.auth-tab[data-tab="register"]')
        page.wait_for_timeout(300)
        shot(page, "01b_注册")
        print("登录/注册页截图完成")

        # ---------- 第 2 步：填写注册表单并提交 ----------
        page.fill("#reg-name", USERNAME)
        page.fill("#reg-pass", PASSWORD)
        # 注册表单还要求选当前水平，选"零基础"即可
        page.select_option("#reg-level", "零基础")
        page.click("#register-form button[type=submit], #register-form .btn")
        page.wait_for_timeout(1500)   # 等注册请求与前端跳转
        print(f"已注册测试账号: {USERNAME}")

        # ---------- 第 3 步：若仍在登录页则用新账号登录 ----------
        if page.locator("#auth-view").is_visible():
            page.click('.auth-tab[data-tab="login"]')
            page.fill("#login-name", USERNAME)
            page.fill("#login-pass", PASSWORD)
            page.click("#login-form button[type=submit], #login-form .btn")
            page.wait_for_timeout(1500)

        # 断言已进入主界面（侧边导航可见），否则中止避免截到错误内容
        page.wait_for_selector(".nav-item", state="visible", timeout=8000)
        print("登录成功，开始遍历功能页")

        # ---------- 第 4 步：逐个导航页截图 ----------
        # 每页点击导航后留 800ms 渲染缓冲，避免截到加载中的空页面
        for view, name in VIEWS:
            page.click(f'.nav-item[data-view="{view}"]')
            page.wait_for_timeout(800)
            shot(page, name)
            # AI 导师页（chat）为百炼式布局升级页：追加模型管理弹窗与会话态截图
            if view == "chat":
                shot_chat_extra(page)

        browser.close()
        print(f"全部完成，共 {2 + len(VIEWS) + 3} 张截图 -> {OUT_DIR}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:   # 截图流程任何一步失败都要给出明确现场
        print(f"截图失败: {exc}")
        raise
