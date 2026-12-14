# PLAN · 对话能力升级：多模态上传 + 深度思考三档 + 联网搜索

> 状态：**待用户验收，未开工** ｜ 生成时间：2026-11-27
> 需求：参照百炼截图——① 输入框 + 号可上传图片/文档发给大模型（视频不做）② 深度思考分「低 / 高 / 极致」三档 ③ 联网搜索开关。

---

## 1. 现状与关键技术决策

| 项 | 现状 | 决策 |
|---|---|---|
| 消息表 | `message(message_id, session_id, role, content, created_at)` 纯文本 | 新增 `message_attachment` 关联表 + `uploads/` 文件存储 |
| 请求模型 | `ChatIn(session_id, message)` | 扩展 `attachment_ids / thinking_level / web_search` 三个可选字段 |
| 消息构造 | `messages=[("system",…), ("human",…)]` 元组式 | 带图片时升级为 LangChain content 列表（`image_url` base64 多模态） |
| 解析库 | python-docx 已有，pypdf 未装 | 装 pypdf；支持 pdf/docx/txt/md/csv/json，正文截断 ≤8000 字防上下文爆炸 |
| provider | 系统 aliyun（qwen3.8-max）+ 用户自配任意模型 | 思考/搜索参数走 **OpenAI 兼容 extra_body 透传**（百炼原生支持）；不支持这些参数的模型 → **明确报错**，绝不静默忽略 |
| 视觉模型 | 默认 chat 模型（deepseek-chat/qwen-max）多为纯文本 | 发图片时若当前模型不支持视觉 → 明确报错提示换 VL 模型（如 qwen-vl-plus），不猜测不降级 |

### 深度思考三档映射（extra_body 注入）

| 档位 | 注入参数（百炼 qwen3 系语义） | 说明 |
|---|---|---|
| 关（默认） | 不注入 | 普通调用 |
| 低 | `enable_thinking=true, thinking_budget=1024` | 轻量推理 |
| 高 | `enable_thinking=true, thinking_budget=16384` | 深入推理 |
| 极致 | `enable_thinking=true, thinking_budget=-1` | 不限预算（模型自行决定上限） |

### 联网搜索

- 开启时注入 `enable_search=true`（百炼 qwen 系原生支持，自动触发搜索引擎并引用结果）。
- 不支持的模型/厂家：API 返回明确业务错误（code 4006「该模型不支持联网搜索」），前端 toast 提示——**行为可预期，绝不假装搜过**。

## 2. 任务清单（11 个，TDD）

### 后端批（A01-A07）

| ID | 涉及文件 | 动作 |
|---|---|---|
| A01 | db/orm.py, schema.sql.sql, scripts/migrate_005_attachments.py(新) | 新表 `message_attachment(attachment_id, student_id, message_id?, filename, mime, kind, size, path, created_at)`；迁移幂等（先建表；message_id 允许先传后绑） |
| A02 | api/v1/uploads.py(新), api/router.py | `POST /api/v1/uploads`（multipart）：类型白名单（png/jpg/jpeg/webp/gif/bmp；pdf/docx/txt/md/csv/json）、图片≤10MB 文档≤20MB、每人总配额 100MB；存 `uploads/{student_id}/{uuid}{ext}`；越权零容忍（附件操作全部双条件过滤） |
| A03 | requirements.txt, services/file_parse.py(新) | 装 pypdf；`extract_text(path, mime)`：pdf→pypdf、docx→python-docx、文本类直接读；统一截断 8000 字（注释说明防上下文爆炸） |
| A04 | models/api.py, api/v1/conversations.py, db/repositories.py | `ChatIn` 加 `attachment_ids: list[str]`（≤5 个）；chat 事务内校验归属与 kind；消息落库时绑定 message_id；`GET messages` 返回附件元数据 |
| A05 | chains/chat_chain.py | 消息构造升级：图片附件→base64 `image_url` content 列表；文档附件→解析文本以 `<document name="…">…</document>` 并入 user 消息（定界+转义，沿用 M1 防注入约定）；视觉/长度异常明确报错 |
| A06 | chains/chat_chain.py, llm/factory.py, core/config.py | `ChatIn.thinking_level(off/low/high/max)` + `web_search(bool)`；`build_custom_model/get_model` 支持传 extra_body；chat 链按需注入；不支持参数的上游错误包装为 4006/4007 业务错误 |
| A07 | tests/test_uploads.py(新), tests/test_chat_multimodal.py(新) | 上传：白名单拒绝 exe/越权访问他人附件/配额超限/大小超限；多模态：FakeModel 打桩捕获消息结构（含 image_url/文档定界文本）、thinking 参数捕获（low/max 注入 budget 正确）、web_search 参数捕获、附件落库绑定 |

### 前端批（A08-A11）

| ID | 涉及文件 | 动作 |
|---|---|---|
| A08 | static/index.html, styles.css | 输入工具行重构：`+` 菜单（上传图片 / 上传文档，含类型与限额提示）、深度思考档位按钮（关/低/高/极致，点击循环或弹出档位菜单）、联网搜索开关（高亮态）；样式对齐百炼截图的浅色 pill 风格 |
| A09 | static/app.js | 附件交互：选文件→POST /uploads→预览 chips（文件名+大小+可移除）；随 chat 请求带 attachment_ids；消息气泡显示附件（图片缩略 / 文档名）；上传中/失败 toast |
| A10 | static/app.js, styles.css | 深度思考与搜索状态管理（state 持久于会话内）、档位高亮、请求参数组装；版本号 bump `?v=20261127-4` |
| A11 | scripts/take_screenshots.py | 新增截图：工具行三控件特写、+ 菜单展开态（软著素材同步） |

## 3. 明确不做

- ❌ 视频（用户明确不要求）
- ❌ 流式输出（SSE）——独立升级项，不与本次混合
- ❌ 图片 OCR 本地解析——图片走模型原生视觉能力
- ❌ 搜索结果缓存/自建搜索聚合——透传 provider 能力
- ❌ 静默降级——不支持思考/搜索/视觉的模型一律明确报错

## 4. 验收标准

- [ ] 上传 png/jpg/pdf/docx/txt 成功入库，exe/超限被拒；他人附件不可绑定
- [ ] 带图片消息在 VL 模型下正常回答（截图验证）；纯文本模型发图片 → 明确错误提示
- [ ] pdf/docx 内容可被导师引用回答（打桩断言 + 人工验证）
- [ ] 深度思考低/高/极致注入 budget 1024/16384/-1（打桩断言）；联网搜索注入 enable_search
- [ ] 全量测试 ≥145 passed；版本号已 bump；软著截图素材同步

## 5. 说明

- 思考/搜索/视觉三类能力**强依赖所选模型**：百炼 qwen3 系与 qwen-vl 系支持最好（你的系统默认就是 aliyun）；DeepSeek 纯文本模型不支持前两者，界面可正常开启但发送时会得到明确的「不支持」提示——这是设计行为，防止假装生效。
