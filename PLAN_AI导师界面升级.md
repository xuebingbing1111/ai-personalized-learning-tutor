# PLAN · AI 导师对话界面升级（百炼风格 + 用户自配模型）

> 状态：**待用户验收，未开工**
> 生成时间：2026-11-27
> 需求来源：用户提供阿里云百炼截图——要求对话界面改为「顶部模型选择 + 居中欢迎语 + 悬浮输入卡片 + 左侧历史会话列表」，支持选择不同模型，模型名 / API Key / Base URL 由用户自行配置。

---

## 1. 现状摸底（证据）

| 项 | 现状 | 证据 |
|---|---|---|
| 会话 API | 已有 5 端点：创建 / 列表 / 消息 / 对话 / 归档 | `api/v1/conversations.py:26-114` |
| 模型获取 | 全局工厂按用途取模型（.env 固定配置），无用户级配置 | `chains/chat_chain.py:109`、`llm/factory.py:66` |
| 数据表 | 11 张，Student 表 6 字段，无模型配置表 | PRAGMA 实查 |
| 前端 | 原生 JS 无构建（app.js 790 行），已有会话列表渲染逻辑可复用 | `static/app.js:206-243` |
| 对话安全 | 单事务 + 回滚（U10 修复）、student_id 从 token 注入（红线） | 已上线，必须保持 |

## 2. 总体设计

### 2.1 数据层：新增 `model_config` 表（第 12 张表）

| 字段 | 类型 | 说明 |
|---|---|---|
| config_id | VARCHAR PK | uuid |
| student_id | VARCHAR FK | 归属学生（唯一来源：token） |
| name | VARCHAR | 显示名，如「DeepSeek-V3」「Qwen-Max」 |
| model_name | VARCHAR | 模型名，如 deepseek-chat / qwen-max |
| base_url | VARCHAR | OpenAI 兼容接口地址 |
| api_key | VARCHAR | **服务端存储，接口只回显脱敏值（sk-****末4位）** |
| is_active | INTEGER | 当前选中（一个学生最多一条 active，切换时事务内先清后设） |
| created_at / updated_at | VARCHAR | 审计 |

- 迁移脚本 `scripts/migrate_003_model_config.py`（幂等，先备份提示，dry-run 默认）。
- **未配置任何模型 → 对话自动回退系统 .env 默认**，零配置可用性不破坏。

### 2.2 API 层：新增 `api/v1/models.py`（5 端点）

```
GET    /api/v1/models/configs          列出本人配置（api_key 脱敏回显）
POST   /api/v1/models/configs          新增配置
PUT    /api/v1/models/configs/{id}     更新（传脱敏值=保留原 key 不覆盖）
DELETE /api/v1/models/configs/{id}     删除（若是 active 则一并清空激活态→回退默认）
PUT    /api/v1/models/configs/{id}/active   切换当前对话模型
```

安全红线沿用：student_id 一律从 token 注入；增删改查全部按本人过滤；配置数上限（如 10 条）防滥用。

### 2.3 对话链：仅 AI 导师使用自定义模型

- `llm/factory.py` 新增 `build_custom_model(cfg)`：按配置构造 `ChatOpenAI(model, base_url, api_key, temperature=0.7)`，失败（Key 无效/网络不通）时**明确报错**（不静默回退，避免用户以为在用自配模型）。
- `chains/chat_chain.py` 的 `get_model("chat")` 调用点改为：查本人 active 配置 → 有则用自定义，无则走原工厂。工具调用循环、记忆检索、单事务回滚逻辑**全部不动**。
- 需求解析链 / 计划生成链保持系统默认配置（边界清晰，也是成本考虑）。

### 2.4 前端：AI 导师页重构为百炼式布局（原生 JS，保持现有主题）

```
┌──────────────────────────────────────────────┐
│ [模型下拉 ▾ DeepSeek-V3] [管理模型] [+ 新会话] │  ← 顶部工具栏
├────────────┬─────────────────────────────────┤
│ 历史会话列表 │  空态：居中大欢迎语              │
│ （聊天页内  │  「你好，今天想学什么？」        │
│  左列，可   │  ┌─────────────────────┐        │
│  点选/删除）│  │ 悬浮输入卡片（圆角阴影）│      │
│            │  └─────────────────────┘        │
│            │  [学习建议][概念解释][练习题][进度]│ ← 快捷胶囊
│            │  会话态：消息流 + 底部输入        │
└────────────┴─────────────────────────────────┘
```

- **模型管理弹窗**：配置列表 + 新增/编辑表单（显示名/模型名/Base URL/API Key），保存后下拉即时刷新；选中即生效。
- 复用现有 `state.sessions`、`renderChatShell`、`sendChat`、axios 封装、toast；删除旧「会话卡片」布局。
- 空态欢迎语 + 快捷胶囊点击即填入输入框。

### 2.5 明确不做

- 不做多轮流式（SSE）改造——本次范围是布局与模型配置，流式是独立升级项
- 不动需求解析 / 计划生成链的模型来源
- 不做模型连通性测试端点（后续可加「测试连接」按钮）
- 不引入前端构建工具，仍是无构建原生实现

## 3. 任务列表（10 个小任务，TDD）

| ID | 前置 | 涉及文件 | 动作 | 验证 |
|---|---|---|---|---|
| M01 | — | db/orm.py, schema.sql.sql | model_config 表 ORM + DDL | schema 检查 |
| M02 | M01 | scripts/migrate_003_model_config.py(新) | 幂等建表迁移 | 备份库验证 |
| M03 | M01 | db/repositories.py | ModelConfigRepo（增删改查/切换 active 事务） | 单测 |
| M04 | M03 | api/v1/models.py(新), api/router.py | 5 端点 + 脱敏回显 + 上限10条 | test_model_config.py |
| M05 | M04 | tests/test_model_config.py(新) | CRUD / 越权 404 / 脱敏回显 / 传脱敏值保留原key / active 唯一性 | RED→GREEN |
| M06 | M03 | llm/factory.py | build_custom_model()，配置无效抛明确异常 | 单测（打桩） |
| M07 | M06 | chains/chat_chain.py | chat 时优先用本人 active 配置，无则回退 | test_chat_custom_model.py(新) |
| M08 | M07 | static/index.html, app.js, styles.css | 聊天页百炼式布局重构（顶部栏/左会话列/空态欢迎/悬浮输入/快捷胶囊） | 截图走查 |
| M09 | M08 | 同上 | 模型管理弹窗（列表/新增/编辑/删除/切换） | 截图走查 + 手工 |
| M10 | M09 | scripts/take_screenshots.py | 更新 AI 导师页截图（顺带刷新软著手册素材） | 重跑截图 |

## 4. 验收标准

- [ ] 空态：居中欢迎语 + 悬浮输入卡片 + 快捷胶囊，视觉贴近百炼截图
- [ ] 左侧历史会话列表可点选、可新建、可删除
- [ ] 可添加 ≥2 个模型配置并在下拉间切换，切换后对话真实走新模型
- [ ] API Key 不明文回显；传脱敏值不覆盖原 key
- [ ] 未配置模型时对话回退系统默认，不影响现有功能
- [ ] 全量测试 ≥110 passed（新增 ~10 用例）；越权用例通过
- [ ] 软著截图/手册素材同步刷新

## 5. 待用户拍板（3 项，不拍板按推荐执行）

| # | 问题 | 推荐 |
|---|---|---|
| 1 | API Key 存哪：服务端 SQLite（脱敏回显）还是仅浏览器 localStorage？ | **服务端**（换设备不丢；对话请求不用携带 Key，更安全；本地部署风险可控） |
| 2 | 自定义模型作用范围：仅 AI 导师对话，还是需求解析/计划生成也用？ | **仅 AI 导师**（需求/计划链走系统默认，成本与稳定性可控） |
| 3 | 模型配置支持多份切换还是只能一份？ | **多份**（百炼式下拉切换，上限 10 条） |
