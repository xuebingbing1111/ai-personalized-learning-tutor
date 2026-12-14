# PLAN · 体验优化三连：会话改名 + 课程库外链教程 + 新 Logo

> 状态：**待用户验收，未开工** ｜ 生成时间：2026-11-27
> 来源：用户试用反馈三项。

---

## 1. 需求与现状

| # | 需求 | 现状（已查证） | 方案概要 |
|---|---|---|---|
| 1 | 会话不能改名 | `conversation.title` 字段存在（创建时可传），但**无改名端点**；列表项只有删除按钮 | 补改名 API + 列表行内重命名交互 |
| 2 | 课程库内容少，关联菜鸟教程等 | `course` 表无链接字段；8 门课只有内置章节 | 表加 `resources` JSON 字段（迁移004），seed 回填真实教程链接，卡片渲染「教程资料」链接组 |
| 3 | Logo 丑 | 登录页 + 侧边栏两处 `.logo-mark` 都是纯文字「学」 | 换成内联 SVG 图标（渐变底 + 开书图形），不引外部资源 |

## 2. 任务清单（6 个，TDD）

| ID | 涉及文件 | 动作 | 验证 |
|---|---|---|---|
| R01 | api/v1/conversations.py, models/api.py, db/repositories.py | 新增 `PUT /conversations/{id}/title`（≤50 字、归属校验、越权 404）；Repo.update_title | tests/test_conversations_rename.py(新)：改名成功/越权404/超长422 |
| R02 | static/app.js, index.html, styles.css | 会话列表项加「重命名」按钮 → 行内编辑（input 替换标题，回车/失焦提交，Esc 取消） | 截图走查 |
| R03 | db/orm.py, schema.sql.sql, scripts/migrate_004_course_resources.py(新), db/seed_courses.py | course 加 `resources TEXT`（JSON `[{name,url}]`）；迁移幂等加列；seed 为 8 门课配 2~3 个真实链接（菜鸟教程 Python3/SQL/NumPy 等 + LangChain 官方文档），**对已有库回填** | 迁移在备份库验证；seed 幂等重跑 |
| R04 | static/app.js, styles.css | 课程卡片渲染「教程资料」链接组（新窗口打开，`rel="noopener"`） | 截图走查 |
| R05 | static/index.html, styles.css | 两处 logo-mark 换内联 SVG（紫渐变圆角底 + 白色开书图形），尺寸自适应登录页/侧边栏两处 | 截图走查 |
| R06 | static/index.html | 静态资源版本号 bump 为 `?v=20261127-3`（防旧缓存） | 强刷验证 |

### 教程链接预置（真实 URL，后续可后台扩展）

| 课程 | 链接 |
|---|---|
| Python 编程入门 | 菜鸟 Python3 教程 / 菜鸟 Python3 实例 |
| Python 面向对象与进阶 | 菜鸟 Python3 面向对象 / 菜鸟 Python3 模块 |
| SQL 与数据库基础 | 菜鸟 SQL 教程 / 菜鸟 MySQL 教程 |
| LangChain 应用开发 | LangChain 官方文档 / 菜鸟大模型简介 |
| 数据分析基础（pandas 等） | 菜鸟 NumPy / 菜鸟 pandas（若有此课按实际课名配） |
| 其余课程 | 按主题就近映射菜鸟教程对应章节，每课 2 个起步 |

> 注：以 seed_courses.py 中实际 8 门课名为准逐课配置，上表为映射思路。

## 3. 明确不做

- 不做教程内容抓取/内嵌 iframe（外链跳转即可，避免版权与维护成本）
- 不动模型配置、对话链、记忆系统
- 不新增第三方图标库（Logo 用手写内联 SVG）

## 4. 验收标准

- [ ] 会话可重命名（回车保存、Esc 取消、越权被拒）
- [ ] 每张课程卡片有「教程资料」链接组，点击新窗口打开菜鸟教程等
- [ ] 登录页 + 侧边栏 Logo 为新 SVG 图标
- [ ] 全量测试 ≥130 passed；`node --check` 通过
- [ ] 强刷后无缓存样式问题（版本号已 bump）
