# AI 个性化学习规划与辅导系统 🤖📚

基于 **大语言模型 + LangChain + FastAPI + 向量化长期记忆** 的个性化学习辅导系统。学生用自然语言描述学习目标，系统自动解析需求、生成阶段化学习计划、按日拆解任务，并由一个带工具调用能力的「AI 导师」持续跟踪进度、答疑和调整计划。

> **📚 项目说明**：这是一个学习项目，完整实现了一份正式的软件需求规格说明书（[SRS-AI-EDU-001 V1.0](docs/srs/SRS-AI-EDU-001-V1.0.pdf)）中的 41 条功能需求、14 条业务规则与 13 条验收标准。代码里每一个设计决策都能在 SRS 里找到出处；配套的 [开发清单与实战教程](docs/AI个性化学习规划与辅导系统-开发清单与实战教程.md) 记录了对新手友好的逐步实现过程，适合作为 LangChain 应用的入门范本阅读。

## ✨ 功能特点

- **自然语言需求解析**：一句话描述「我想三个月内学会 Python 数据分析，每天 1 小时」，LLM 自动抽取目标、水平、周期、每日时长、薄弱点等结构化字段；缺字段会主动追问，解析失败自动降级而不是崩掉
- **两阶段学习计划**：生成的是**草稿**，学生确认后才落库成正式计划（防止 AI 直接改动学习节奏），支持确认时微调、后期调整截止日期并留痕
- **任务与进度管理**：计划自动拆解为按日任务，支持开始 / 完成 / 延期 / 恢复；完成率由 **SQL 实时统计**，绝不让模型"估算"
- **AI 导师对话**：支持多轮会话、会话重命名与历史记忆，模型可自主调用 5 个工具（查课程目录 / 查学生画像 / 查真实进度 / 生成计划草稿 / 更新任务状态）后再回答
- **多模态与增强问答**：对话可附带图片（png/jpg/jpeg/webp/gif/bmp，单张 ≤10MB）与文档（pdf/docx/txt/md/csv/json，单份 ≤20MB）；可开启**深度思考**（off/low/high/max 推理预算）与**联网搜索**，通过模型兼容的扩展参数注入，模型不支持时给出明确提示而非直接报错
- **学生自配模型**：每人最多保存 10 套模型配置（名称 / 模型名 / Base URL / API Key），可一键切换当前对话模型；密钥全程脱敏回显，删除激活配置后自动回退系统默认模型
- **向量化长期记忆**：自动沉淀「学习目标 / 薄弱点 / 偏好」三类记忆，采用**关键词 + 语义向量双路召回（RRF 融合）**检索；新信息与旧记忆冲突时自动协调（更新 / 保留 / 忽略）并全程留痕
- **数据隔离与安全**：所有查询强制按 `student_id` 过滤，工具层会**覆盖**模型传入的任何身份参数；JWT 密钥启动强制校验、CORS 白名单、OpenAPI 文档默认关闭
- **先修关系校验**：8 门种子课程带先修链，选课与计划生成时自动检查依赖（BR-003）
- **开箱即用的 Web 界面**：原生 HTML/CSS/JS 单页应用，无构建步骤，登录后在同一个端口即可使用全部功能

## 🎬 项目演示

启动后浏览器打开 `http://127.0.0.1:8000` 即可看到完整界面。以下截图来自本地实际运行（测试账号数据，无真实个人信息）：

### 入门：登录与概览

| 登录页 | 注册页 |
|:---:|:---:|
| <img src="docs/screenshots/01-login.png" alt="登录页" width="420"> | <img src="docs/screenshots/02-register.png" alt="注册页" width="420"> |

| 概览：需求 / 进度 / 今日任务 / 快捷入口 |
|:---:|
| <img src="docs/screenshots/03-dashboard.png" alt="概览页" width="680"> |

### 核心：AI 导师对话

| AI 导师主界面 | 模型管理（自配模型） |
|:---:|:---:|
| <img src="docs/screenshots/04-ai-tutor.png" alt="AI 导师主界面" width="420"> | <img src="docs/screenshots/05-model-management.png" alt="模型管理" width="420"> |

| 多轮对话（记忆 + 工具调用） | 工具行与附件上传 |
|:---:|:---:|
| <img src="docs/screenshots/06-chat.png" alt="多轮对话" width="420"> | <img src="docs/screenshots/07-attachments.png" alt="工具行与附件" width="420"> |

### 学习闭环：计划 → 任务 → 进度

| 学习计划（三步向导） | 我的任务 |
|:---:|:---:|
| <img src="docs/screenshots/08-learning-plan.png" alt="学习计划" width="420"> | <img src="docs/screenshots/09-tasks.png" alt="我的任务" width="420"> |

| 学习进度（SQL 实时统计） |
|:---:|
| <img src="docs/screenshots/10-progress.png" alt="学习进度" width="680"> |

### 数据与知识：记忆与课程

| 长期记忆（混合检索 + 变更留痕） | 课程库（先修链） |
|:---:|:---:|
| <img src="docs/screenshots/11-memory.png" alt="长期记忆" width="420"> | <img src="docs/screenshots/12-courses.png" alt="课程库" width="420"> |

### 页面功能速查

| 页面 | 说明 |
|---|---|
| 登录 / 注册 | 支持学生（student）与教师（teacher）两种角色 |
| 概览 | 当前需求、计划进度条、今日任务、快捷入口 |
| AI 导师 | 多会话聊天（支持重命名），上传图片/文档提问，可切换深度思考与联网搜索；展示命中的记忆、调用的工具与响应耗时 |
| 模型管理 | 增删改自己的模型配置，一键切换当前对话模型，密钥脱敏显示 |
| 学习计划 | 三步向导：描述需求 → 确认解析结果 → 预览并确认计划草稿 |
| 任务 | 按日期 / 阶段 / 状态过滤，一键开始、完成、延期 |
| 进度 | 总体完成率 + 分阶段统计（数据来自数据库统计） |
| 记忆 | 混合检索、手动添加、按类型分组、查看变更留痕 |
| 课程 | 8 门课程卡片，查看先修链与先修检查结果 |

## 🏗️ 项目结构

```
AI个性化学习规划与辅导系统/
├── app.py                       # FastAPI 入口：lifespan 建库+播种、路由注册、静态页面挂载
├── requirements.txt             # Python 依赖清单
├── pytest.ini                   # 测试配置
├── .env.example                 # 环境变量模板（复制为 .env 后填 Key）
│
├── core/                        # 基础层：配置、日志、错误、安全、依赖注入
│   ├── config.py               # 全局配置（pydantic-settings，禁止业务代码直接读 os.getenv）
│   ├── logging.py              # 结构化 JSON 行日志
│   ├── errors.py               # 统一错误码与异常族
│   ├── exception_handlers.py   # 全局异常处理器（保证响应信封一致）
│   ├── security.py             # 密码 PBKDF2 哈希 + 自实现 HS256 JWT（无 PyJWT 依赖）
│   ├── deps.py                 # FastAPI 依赖：从 Bearer Token 取当前用户/学生
│   └── timing.py               # 计时上下文管理器
│
├── db/                          # 数据层
│   ├── orm.py                  # 13 张表的 SQLAlchemy ORM 模型 + 引擎/会话
│   ├── repositories.py         # 仓储层：所有私有数据查询强制 student_id 过滤
│   ├── seed_courses.py         # 8 门种子课程与章节数据（幂等播种）
│   └── seed_teacher.py         # 离线创建教师账号（注册接口只允许学生）
│
├── models/                      # Pydantic 模型（DTO）
│   ├── api.py                  # 各接口的请求/响应模型
│   ├── requirement.py          # 学习需求模型 + 解析结果（含缺失字段判定）
│   ├── plan.py                 # 计划草稿/阶段/任务模型（含阶段不重叠校验）
│   ├── tool_result.py          # 工具统一返回结构（成功/失败 + 给模型看的 JSON）
│   └── enums.py                # 角色、任务状态、计划状态、记忆类型枚举
│
├── services/                    # 业务规则层（纯逻辑，可单测）
│   ├── progress_service.py     # ★ 全项目唯一完成率来源（BR-004）
│   ├── plan_rules.py           # 每日时长上限（BR-002）、先修校验（BR-003）
│   ├── course_service.py       # 先修依赖链构建与环检测
│   ├── permission.py           # 本人/教师权限判断
│   └── file_parse.py           # 附件文本解析（对话中的文档附件转文本）
│
├── llm/
│   └── factory.py              # 模型工厂：按用途取温度/超时、实例缓存、三厂家切换
│
├── prompts/                     # 提示词注册表
│   ├── registry.py             # 统一注册/渲染入口
│   ├── requirement_prompts.py  # 需求解析 + 修复重试
│   ├── plan_prompts.py         # 计划生成（含 JSON 结构模板与硬规则）
│   ├── chat_prompts.py         # 导师对话（画像+记忆+进度+历史四块拼装）
│   └── memory_prompts.py       # 记忆抽取 + 冲突协调
│
├── tools/                       # LangChain 工具层
│   ├── schemas.py              # 5 个工具的参数模型（全部 extra=forbid）
│   ├── course_tools.py         # 查询课程目录
│   ├── student_tools.py        # 查询学生画像
│   ├── progress_tools.py       # 查询真实学习进度
│   ├── plan_tools.py           # 生成计划草稿
│   ├── task_tools.py           # 更新任务状态
│   └── registry.py             # ★ dispatch：校验参数并强制注入 student_id（防越权）
│
├── memory/                      # 长期记忆子系统
│   ├── vector_store.py         # 本地哈希伪向量（零依赖）+ 真实 Embedding 可切换
│   ├── short_term.py           # 短期记忆：会话历史拼装
│   ├── extractor.py            # 从文本抽取记忆候选
│   ├── conflict.py             # 新旧记忆冲突协调（create/update/keep/ignore）
│   ├── retriever.py            # ★ 混合检索：关键词 + 向量 + RRF 融合
│   └── long_term.py            # 记忆生命周期：事件触发→抽取→协调→落库→留痕
│
├── chains/                      # LangChain 链编排
│   ├── common.py               # JSON 清洗、解析、退化兜底等公共工具
│   ├── requirement_chain.py    # 需求解析链（失败先修复重试，再降级追问）
│   ├── plan_chain.py           # 计划生成链（校验→不落库，交由接口层）
│   └── chat_chain.py           # ★ 对话链（工具调用循环，最多 3 轮）
│
├── api/                         # HTTP 接口层
│   ├── envelope.py             # 统一响应信封 {code, message, data}
│   ├── router.py               # 路由聚合
│   └── v1/                     # 10 个业务路由模块（共 39 个端点）
│       ├── auth.py             # 注册 / 登录 / 当前用户
│       ├── requirements.py     # 需求解析 / 保存 / 查询 / 修改
│       ├── plans.py            # 生成草稿 / 查看 / 确认 / 当前计划 / 调整
│       ├── tasks.py            # 任务列表 / 进度 / 状态更新 / 延期
│       ├── conversations.py    # 会话管理 / 重命名 / 对话
│       ├── memory.py           # 记忆增删查 / 混合检索 / 变更事件
│       ├── courses.py          # 课程目录 / 先修链 / 先修检查
│       ├── students.py         # 学生概览
│       ├── models.py           # ★ 学生自配模型（增删改查 / 切换激活，密钥脱敏）
│       └── uploads.py          # ★ 附件上传与元数据（白名单 + 配额）
│
├── static/                      # 前端单页应用（原生实现，无构建）
│   ├── index.html
│   ├── styles.css
│   └── app.js
│
├── tests/                       # pytest 测试套件（26 个文件 / 150 个用例，全部离线）
│   ├── conftest.py             # 测试夹具：临时数据库 + FakeModel 打桩
│   ├── test_auth*.py           # 认证、越权与安全启动校验
│   ├── test_requirements.py    # 需求解析与保存
│   ├── test_plans.py           # 计划生成与两阶段确认
│   ├── test_tasks.py           # 任务状态与完成率
│   ├── test_memory*.py         # 记忆写入、混合检索与去重
│   ├── test_chat*.py           # 对话、工具调用、多模态、自配模型与回滚
│   ├── test_model_config.py / test_uploads.py  # 自配模型与附件上传
│   ├── test_app_hardening.py   # Web 加固（CORS / Docs 开关 / 健康检查）
│   └── test_acceptance.py      # ★ SRS 13 条验收标准 AT-001 ~ AT-013
│
├── scripts/                     # 便捷脚本
│   ├── run.ps1                 # Windows 启动脚本
│   ├── run.sh                  # macOS / Linux 启动脚本
│   ├── test.ps1                # Windows 测试脚本
│   ├── migrate_001~005_*.py    # 数据库增量迁移（记忆去重 / 计划列 / 模型配置 / 课程资源 / 附件）
│   └── gen_copyright_*.py / take_screenshots.py / verify_copyright_materials.py  # 材料生成与校验工具
│
├── docs/                        # 项目文档
│   ├── AI个性化学习规划与辅导系统-开发清单与实战教程.md
│   ├── screenshots/             # 12 张运行截图（供 README 与演示引用）
│   └── srs/
│       └── SRS-AI-EDU-001-V1.0.pdf   # 需求规格说明书原件
│
└── data/                        # 运行时数据库目录（.gitignore 已排除 *.db）
```

## 🚀 快速开始

### 环境要求

- **Python 3.11+**
- **一个大模型 API Key**（任选其一：DeepSeek / 火山方舟 Ark / 阿里云百炼）
- 无需 Node.js、无需前端构建、无需向量数据库

### 1. 获取代码并创建虚拟环境

```bash
git clone <your-repo-url>
cd AI个性化学习规划与辅导系统

python -m venv .venv

# Windows
.\.venv\Scripts\Activate.ps1

# macOS / Linux
source .venv/bin/activate
```

### 2. 安装依赖

```bash
pip install -r requirements.txt
```

### 3. 配置环境变量

复制模板并填入你的 Key：

```bash
# Windows PowerShell
Copy-Item .env.example .env

# macOS / Linux
cp .env.example .env
```

编辑 `.env`，有两项**必填**（缺任一都会拒绝启动）：

1. 你所用厂家的 Key；
2. `JWT_SECRET` —— 登录令牌签名密钥，空值或默认占位值会触发 fail-fast 直接拒启。先生成再填入：

```bash
python -c "import secrets;print(secrets.token_urlsafe(32))"
```

```env
# 选择生效的厂家：deepseek / ark / aliyun
LLM_PROVIDER=deepseek

# ---------- 以 DeepSeek 为例 ----------
DEEPSEEK_API_KEY=sk-your-real-key-here
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-chat

# ---------- 必填：粘贴上面命令生成的随机串 ----------
JWT_SECRET=粘贴生成的随机字符串

# ---------- 可选（默认值见 .env.example） ----------
DOCS_ENABLED=false                 # true 才开放 /docs 接口文档，生产保持 false
CORS_ORIGINS=["http://127.0.0.1:8000","http://localhost:8000"]
DEFAULT_DAILY_MINUTES=60           # 需求未采集每日时长时的默认值
EMBEDDING_BASE_URL=                # 留空则复用当前 LLM 厂家的 Base_URL
```

**三家厂商的配置要点**：

| 厂家 | `LLM_PROVIDER` | 必填变量 | 说明 |
|---|---|---|---|
| DeepSeek | `deepseek` | `DEEPSEEK_API_KEY` | 官方地址 `https://api.deepseek.com` |
| 火山方舟 | `ark` | `ARK_API_KEY`、`ARK_MODEL` | `ARK_MODEL` 需填**推理接入点 ID 或模型 ID** |
| 阿里云百炼 | `aliyun` | `DASHSCOPE_API_KEY`、`DASHSCOPE_BASE_URL` | 使用 `compatible-mode/v1` 结尾的 OpenAI 兼容地址 |

> **模型选择建议**：计划生成需要模型输出较长且结构化的 JSON，建议选择上下文较长、指令遵循较好的模型（如 `deepseek-chat`、`qwen-max` 系列）。使用较慢的模型时，生成计划可能需要 1~3 分钟，属正常现象（本项目已为该用途单独设置 300 秒超时）。

### 4. 启动服务

方式一（推荐，自动定位 Python 与端口）：

```powershell
# Windows
.\scripts\run.ps1

# macOS / Linux
chmod +x scripts/run.sh
./scripts/run.sh
```

方式二（直接使用 uvicorn，任何平台通用）：

```bash
python -m uvicorn app:app --reload --port 8000
```

> **Windows 提示**：如果运行 `.ps1` 脚本时报「无法加载文件 … 未对文件进行数字签名」，说明当前 PowerShell 执行策略禁止运行脚本。任选一种方式解决：
>
> ```powershell
> # 1) 仅本用户放行本地脚本（推荐，只需一次）
> Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
>
> # 2) 或临时绕过执行策略运行
> powershell -ExecutionPolicy Bypass -File .\scripts\run.ps1
>
> # 3) 或干脆不用脚本，直接执行上面的 python -m uvicorn 命令
> ```

首次启动会自动完成：校验安全配置（JWT_SECRET）→ 创建 SQLite 数据库（`data/ai_tutor.db`，13 张表）→ 播种 8 门课程 → 挂载前端页面。若 `.env` 未填 JWT_SECRET，会在这一步拒绝启动并给出生成指引。

### 5. 访问应用

打开浏览器访问 **http://127.0.0.1:8000**

| 地址 | 说明 |
|---|---|
| `http://127.0.0.1:8000/` | Web 应用界面 |
| `http://127.0.0.1:8000/docs` | Swagger 交互式 API 文档（**默认关闭**，需在 `.env` 设 `DOCS_ENABLED=true` 后重启） |
| `http://127.0.0.1:8000/healthz` | 健康检查（仅返回 `{"status":"ok"}`，不回显内部配置） |

### 6. 运行测试

```bash
# Windows
.\scripts\test.ps1

# 任意平台
python -m pytest
```

测试 **全部离线运行**：用假模型（FakeModel）替换真实 LLM 调用，不消耗 token、不需要网络、不需要 API Key。共 26 个测试文件 / 150 个用例，覆盖安全加固、多模态对话、自配模型、附件上传等全部升级功能。测试采用 FakeModel 打桩，不依赖真实 Key 即可执行。

## 📖 使用指南

### 基本使用流程

1. **注册账号**：打开首页选择「注册」，填写姓名、用户名、密码，角色选**学生**（教师账号可查看学生概览，但无法使用学生专属功能）

2. **描述学习需求**：进入「学习计划」→ 第一步输入自然语言，例如：
   - `我想在三个月内学会 Python 数据分析，每天能学 1 小时，函数和循环一直没搞懂`
   - `我是零基础，想两个月内掌握 SQL 基础，每天 40 分钟`
   - `还有两个月要考英语口语，每天 30 分钟练习`

3. **确认解析结果**：系统返回结构化字段（学习目标、当前水平、周期、每日时长、薄弱点）。若信息不足，会显示需要补充的问题；字段可手动修改后再保存

4. **预览并确认计划**：点击「生成计划草稿」，AI 按课程先修顺序拆出阶段与每日任务。**此时尚未生效**——检查无误后点击「确认计划」，任务才正式生成

5. **和 AI 导师对话**：进入「AI 导师」直接提问，例如：
   - `我的学习进度怎么样？`（模型会先调用工具查真实完成率再回答）
   - `我今天该学什么？`
   - `装饰器太难了，换个方式讲讲`

6. **跟踪进度**：在「任务」页开始 / 完成 / 延期任务；在「进度」页查看总体完成率与分阶段统计

7. **查看记忆**：「记忆」页可以看到系统自动沉淀的学习目标与薄弱点，支持混合检索与变更留痕查看

### 高级用法

- **调整计划**：在「学习计划」页的当前计划卡片中展开「调整计划」，填写调整原因与新的截止日期（原因会写入审计留痕）
- **手动添加记忆**：在「记忆」页添加自定义的目标 / 薄弱点 / 偏好，帮助 AI 更了解你
- **先修检查**：「课程」页可查看任一课程的完整先修依赖链，学生账号还可做先修检查
- **切换模型**：在「模型管理」页添加自己的模型（OpenAI 兼容接口），点击「设为当前」后对话即改用该模型；取消激活可随时回退系统默认
- **附带附件提问**：在「AI 导师」对话中上传图片或文档再发送，可开启「深度思考」「联网搜索」（需模型本身支持，如 qwen3 系列）
- **重命名会话**：在会话列表中对历史会话改名，便于按主题归档

## 🔌 API 接口

所有业务接口以 `/api/v1` 为前缀，响应统一为信封格式：

```json
{ "code": 0, "message": "ok", "data": { ... } }
```

`code` 为 0 表示成功，非 0 表示业务错误（HTTP 状态码同时给出对应语义，如 401/403/404/422）。需要鉴权的接口请带上请求头 `Authorization: Bearer <token>`。

### 认证 `/api/v1/auth`

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/register` | 注册并直接返回 token |
| POST | `/login` | 登录 |
| GET | `/me` | 获取当前用户信息 |

### 学习需求 `/api/v1/requirements`

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/parse` | 自然语言 → 结构化需求（含缺失字段与追问） |
| POST | `` | 保存需求（自动废止旧需求并触发记忆沉淀） |
| GET | `/current` | 查询当前有效需求 |
| PATCH | `/current` | 修改当前需求 |

### 学习计划 `/api/v1/plans`

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/generate` | 生成计划**草稿**（不落正式表） |
| GET | `/drafts/{draft_id}` | 查看草稿 |
| POST | `/drafts/{draft_id}/confirm` | 确认草稿，生成正式计划与任务 |
| GET | `/current` | 当前正式计划（含进度与任务） |
| POST | `/current/adjust` | 调整计划截止日期（需填原因） |

### 任务 `/api/v1/tasks`

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `` | 任务列表（支持 `day` / `stage` / `status` 过滤） |
| GET | `/progress` | 学习进度（总体 + 分阶段，数据来自 SQL 统计） |
| PATCH | `/{task_id}/status` | 更新任务状态 |
| POST | `/{task_id}/defer` | 延期任务（保留原状态） |

### 对话 `/api/v1/conversations`

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `` | 新建会话 |
| GET | `` | 会话列表 |
| GET | `/{session_id}/messages` | 历史消息 |
| POST | `/{session_id}/chat` | 发送消息并获取导师回复（支持附件、深度思考、联网搜索） |
| PUT | `/{session_id}/title` | 重命名会话标题 |
| DELETE | `/{session_id}` | 归档会话 |

### 记忆 `/api/v1/memory`

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `` | 记忆列表 |
| POST | `` | 手动新增/更新记忆 |
| POST | `/search` | 混合检索（关键词 + 语义，RRF 融合） |
| DELETE | `/{memory_id}` | 软删除记忆 |
| GET | `/{memory_id}/events` | 查看该记忆的变更留痕 |

### 模型配置 `/api/v1/models`（学生自配模型）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/configs` | 本人配置列表（api_key 脱敏回显） |
| POST | `/configs` | 新增配置（每人上限 10 条） |
| PUT | `/configs/{config_id}` | 更新配置（传脱敏值或空 key 表示保留原 key） |
| PUT | `/configs/{config_id}/active` | 切换为当前对话模型 |
| DELETE | `/configs/active` | 取消激活，回退系统默认模型 |
| DELETE | `/configs/{config_id}` | 删除配置 |

### 附件上传 `/api/v1/uploads`

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `` | 上传附件（multipart/file，返回 `attachment_id` 供 chat 绑定） |
| GET | `/{attachment_id}` | 查询附件元数据（按本人过滤，不返回磁盘路径） |

### 课程与其他

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/courses` | 课程目录 |
| GET | `/api/v1/courses/{course_id}/chain` | 完整先修依赖链 |
| GET | `/api/v1/courses/{course_id}/prerequisite-check` | 先修检查（仅学生） |
| GET | `/api/v1/students/{student_id}/overview` | 学生概览（本人或教师） |
| GET | `/healthz` | 健康检查 |

## 🛠️ 技术架构

### 技术栈

| 层次 | 技术 | 作用 |
|---|---|---|
| Web 框架 | **FastAPI** | 异步 API、自动 OpenAPI 文档、依赖注入 |
| 大模型 | **LangChain + langchain-openai** | 统一 OpenAI 兼容协议，支持三家厂商切换 |
| 数据校验 | **Pydantic v2** | 请求/响应/工具参数/模型输出的结构化校验 |
| 配置 | **pydantic-settings** | 环境变量 + `.env` 类型校验 |
| 数据库 | **SQLAlchemy 2.x + SQLite** | ORM 与事务，13 张表，外键约束开启 |
| 向量检索 | **自实现（哈希向量 + RRF）** | 零依赖、可离线、可切换真实 Embedding |
| 鉴权 | **标准库 hmac/sha256** | PBKDF2 密码哈希 + HS256 JWT，启动强校验密钥 |
| 多模态 | **LangChain image_url + 文档转文本** | 图片走 base64 data URL，文档抽取文本并入上下文 |
| 附件存储 | **本地文件系统 + UUID 命名** | 白名单/大小/配额三重校验，路径穿越防护 |
| 测试 | **pytest + httpx** | 150 个用例，含全部 13 条验收标准 |
| 前端 | **原生 HTML/CSS/JS** | 无构建步骤，随服务一起分发 |

### 分层设计

```
请求 → api/v1（校验 + 鉴权）
         ↓
      chains（LLM 编排：解析 / 计划 / 对话）
         ↓                    ↘
      tools（工具注册与调度）    memory（记忆读写与检索）
         ↓                    ↙
      services（业务规则，纯逻辑）
         ↓
      db/repositories（数据访问，强制数据隔离）
         ↓
      SQLite
```

**关键约束：**

- **链不落库**：`chains/` 只负责调用模型与校验输出，所有写库动作在接口层完成，便于控制事务与两阶段确认
- **完成率单一来源**：`services/progress_service.py` 是全项目唯一计算完成率的地方
- **工具统一出口**：所有工具经 `tools/registry.dispatch` 调用，参数校验与身份注入集中在一处

## 🧠 核心设计

### 1. 需求解析：先修复、再降级

模型输出不是 JSON 或字段类型不对时，不是直接报错，而是把**错误原因回喂给模型**重新生成一次（repair）；仍失败则降级为「空需求 + 追问全部字段」，用户至少能继续操作，不会卡死。

### 2. 计划两阶段确认（对应 SRS BR-007）

```
POST /plans/generate  →  LLM 生成  →  Pydantic 校验  →  业务规则校验  →  存草稿表
                                                                         ↓
学生检查 / 微调  →  POST /plans/drafts/{id}/confirm  →  再校验  →  写正式计划 + 批量建任务
```

草稿阶段任务表为空，未确认的计划永远不会出现在学生的任务列表里。

### 3. 对话链的工具循环

```
用户问题
   ↓
拼装上下文（学生画像 + 命中的长期记忆 + 真实进度 + 会话历史）
   ↓
模型返回 tool_calls？ ──否──→ 直接输出回答
   ↓是
dispatch 执行工具（强制注入当前 student_id）→ 结果回喂模型
   ↓
继续循环（最多 3 轮）→ 超过上限则强制收敛并作答
```

### 4. 向量化长期记忆

| 环节 | 实现 |
|---|---|
| 触发 | 仅 4 类白名单事件：保存需求 / 确认计划 / 完成任务 / 对话结束 |
| 抽取 | LLM 抽取为 `{type, key, content, confidence}`，类型限 goal / weakness / preference |
| 存储 | 写入 `user_memory` 表，向量以 JSON 存在同表的 `embedding` 字段 |
| 冲突 | 新旧记忆比对：`create` / `update` / `keep` / `ignore`，每次决定都写 `memory_event` 留痕 |
| 检索 | 关键词命中排名 + 向量余弦排名，用 **RRF（k=60）** 融合，避免单一策略失真 |
| 向量 | 默认本地哈希伪向量（中文 2-gram + 英文词哈希到 512 维，L2 归一化）；设 `EMBEDDING_PROVIDER=openai` 可切换真实接口 |

### 5. 多模态对话与能力扩展

```
用户消息 + 附件
   ↓
图片附件 → base64 data URL（image_url part）；文档附件 → 抽取文本并入 text part
   ↓
thinking_level / web_search → extra_body 扩展参数（enable_thinking / thinking_budget / enable_search）
   ↓
模型不支持时按错误类型给出可读提示（联网搜索 4006 / 深度思考 4007 / 视觉 4008）
```

`thinking_level` 为 `off/low/high/max`，非 `off` 时同时追加一句软约束提示并注入推理预算；学生可在「模型管理」切换自己的模型，删除激活配置后自动回退系统默认模型。

### 6. 防越权的三道闸

1. 接口层：`get_current_student` 从 Token 解出身份，不信任请求体里的任何 id
2. 工具层：`dispatch()` **覆盖**模型传入的 `student_id`，模型无论怎么填都会被改回本人
3. 数据层：仓储层所有私有数据查询带 `student_id` 条件，越权统一返回 404

模型配置与附件的 Key/文件同样按学生隔离：Key 回显一律脱敏（仅保留末 4 位），越权返回 404 且不泄露资源是否存在。

## ⚠️ 注意事项

### 安全提示

- 本项目为**教学 / 演示级别**，请勿直接暴露在公网
- `.env` 中含 API Key，已被 `.gitignore` 排除，**请勿提交到仓库**
- `JWT_SECRET` 为**必填项且启动时强制校验**：缺失或使用默认占位值会直接拒绝启动。生成方式：`python -c "import secrets;print(secrets.token_urlsafe(32))"`
- 教师账号不可通过注册接口创建（注册一律为 student），仅可由 `db/seed_teacher.py` 离线创建
- CORS 已收紧为白名单（`CORS_ORIGINS` 配置）；`/docs` 默认关闭（`DOCS_ENABLED` 控制）；`/healthz` 不回显内部配置
- **已知限制（JWT 吊销）**：无令牌黑名单机制，改密或账号失效后旧 token 在有效期内（默认 24h）仍可用
- SQLite 为单文件数据库，适合单机与小规模演示

### 使用建议

- **API Key 安全**：泄漏后请立即在各云厂商控制台吊销
- **生成耗时**：计划生成需要模型输出较长 JSON，慢模型可能需 1~3 分钟，请耐心等待
- **成本控制**：测试套件完全离线，不产生费用；本地哈希向量也无需 Embedding 接口开销
- **数据重置**：删除 `data/ai_tutor.db` 后重启即可回到初始状态（课程会自动重新播种）

## 🔍 调试与日志

### 日志

- 服务日志为**结构化 JSON 行**，包含时间、级别、logger、消息与关键字段
- 通过 `.env` 的 `LOG_LEVEL` 调整级别（如 `DEBUG` 可看到更多细节）

### 常见问题

| 现象 | 原因与解决 |
|---|---|
| 启动报 `JWT_SECRET 未配置 / 仍是默认值` | 按提示运行 `python -c "import secrets;print(secrets.token_urlsafe(32))"` 生成随机串填入 `.env` 后重启 |
| 启动报 `厂家 xxx 的 API Key 未配置` | `.env` 未填写或 `LLM_PROVIDER` 与所填 Key 不匹配 |
| 生成计划超时 / 失败 | 模型过慢或输出不合规；换用更强的模型，或重试一次 |
| 返回 401 | Token 过期或未带 `Authorization` 头，重新登录 |
| 返回 403「该功能仅学生账号可用」 | 当前登录的是教师账号 |
| 上传附件报「不支持的文件类型 / 超过大小限制 / 配额已用尽」 | 检查后缀是否在白名单、单文件是否超限（图片 10MB / 文档 20MB）、每人上限 100MB 与 50 个 |
| 开启深度思考 / 联网搜索后报 4006 / 4007 | 当前模型不支持该能力，换用支持推理/搜索的模型（如 qwen3 系列），或关闭对应开关 |
| 对话回答里没有真实进度 | 模型未调用工具；可直接问「我的学习进度是多少」，提示词已强制要求查库 |
| `python` 命令不可用（Windows） | 使用虚拟环境中的解释器，或先执行 `activate` |

### 验证服务是否正常

```bash
curl http://127.0.0.1:8000/healthz
# {"status":"ok"}
```

## 📚 配套文档

| 文档 | 内容 |
|---|---|
| [开发清单与实战教程](docs/AI个性化学习规划与辅导系统-开发清单与实战教程.md) | 从 SRS 拆解到代码落地的完整教程（14 个部分），适合新手按顺序学习 |
| [软件需求规格说明书](docs/srs/SRS-AI-EDU-001-V1.0.pdf) | 原始 SRS 文档 |
| [界面截图目录](docs/screenshots/) | 12 张运行截图（登录 / 概览 / AI 导师 / 模型管理 / 计划 / 任务 / 进度 / 记忆 / 课程），供文档与演示引用 |

**建议学习路径**：SRS 需求拆解 → 环境准备与首次模型调用 → 数据库与模型层 → 服务与业务规则 → 工具层 → 记忆子系统 → 三条链 → 接口层 → 前端 → 验收测试。

## 📝 开发计划

- [x] 需求解析（含缺失字段追问与降级）
- [x] 学习计划两阶段确认
- [x] 任务管理与完成率统计
- [x] AI 导师对话与工具调用
- [x] 向量化长期记忆与混合检索
- [x] 记忆冲突协调与变更留痕
- [x] 课程先修链校验
- [x] Web 界面（8 个视图）
- [x] 安全加固（JWT 强校验 / CORS 白名单 / 文档默认关闭）
- [x] 多模态对话（图片、文档附件）与深度思考 / 联网搜索
- [x] 学生自配模型与会话重命名、消息条数限制
- [x] 附件上传（白名单 / 大小 / 配额三重校验）
- [x] 150 个测试（含 13 条 SRS 验收标准）
- [ ] 真实 Embedding 服务接入与向量库（如 Chroma / pgvector）
- [ ] 流式输出（SSE / WebSocket）提升对话体验
- [ ] 教师端学情分析看板
- [ ] 学习提醒与通知（邮件 / 站内信）
- [ ] 多轮计划重排（学生进度落后时自动重排）
- [ ] Docker 一键部署
- [ ] 更多课程与知识图谱

## 🤝 贡献

欢迎提交 Issue 和 Pull Request！

## 📄 License

[MIT License](LICENSE)