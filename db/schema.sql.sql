-- db/schema.sql.sql
PRAGMA foreign_keys = ON;

-- ============ 基线 8 张表（SRS 附录 C） ============
CREATE TABLE IF NOT EXISTS student (
  student_id   TEXT PRIMARY KEY,
  name         TEXT NOT NULL,
  level        TEXT,
  role         TEXT NOT NULL DEFAULT 'student',   -- student / teacher（第 2 章角色）
  password_hash TEXT,                              -- 登录用（第 12.4 节）
  created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS course (
  course_id     TEXT PRIMARY KEY,
  name          TEXT NOT NULL,
  category      TEXT,
  chapters      TEXT,        -- JSON 字符串：[{"title":..,"minutes":..,"practice":..}]
  prerequisites TEXT,        -- JSON 字符串：["course_id", ...]
  total_minutes INTEGER,
  -- R03：外部教程链接，JSON 字符串：[{"name":"菜鸟 Python3 教程","url":"https://..."}]
  resources     TEXT,
  status        TEXT NOT NULL DEFAULT 'active'
);

CREATE TABLE IF NOT EXISTS learning_plan (
  plan_id    TEXT PRIMARY KEY,
  student_id TEXT NOT NULL REFERENCES student(student_id),
  goal       TEXT NOT NULL,
  start_date TEXT NOT NULL,
  end_date   TEXT NOT NULL,
  status     TEXT NOT NULL DEFAULT 'draft',   -- draft / formal / archived
  -- U12/M4：每日学习时长（分钟）。历史数据为 NULL（迁移脚本 migrate_002 补列）
  daily_minutes INTEGER,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_plan_student ON learning_plan(student_id, status);

CREATE TABLE IF NOT EXISTS learning_task (
  task_id         TEXT PRIMARY KEY,
  plan_id         TEXT NOT NULL REFERENCES learning_plan(plan_id),
  title           TEXT NOT NULL,
  planned_minutes INTEGER,
  status          TEXT NOT NULL DEFAULT 'not_started',  -- not_started/in_progress/done/deferred
  due_date        TEXT,
  stage           TEXT,                                   -- 所属阶段名（FR-013 按阶段查询）
  -- U15/M6：任务关联课程 ID（模型结构化输出 + 后端校验）；旧数据为 NULL 走标题匹配降级
  course_id       TEXT,
  original_status TEXT,                                   -- 延期时保留原始状态（FR-016）
  completed_at    TEXT
);
CREATE INDEX IF NOT EXISTS idx_task_plan_date ON learning_task(plan_id, due_date);
CREATE INDEX IF NOT EXISTS idx_task_status ON learning_task(status);

CREATE TABLE IF NOT EXISTS conversation (
  session_id TEXT PRIMARY KEY,
  student_id TEXT NOT NULL REFERENCES student(student_id),
  title      TEXT,
  status     TEXT NOT NULL DEFAULT 'active',   -- active / archived（FR-036）
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_conv_student ON conversation(student_id, status);

CREATE TABLE IF NOT EXISTS message (
  message_id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES conversation(session_id),
  role       TEXT NOT NULL,     -- user / assistant / system
  content    TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_msg_session ON message(session_id, created_at);

CREATE TABLE IF NOT EXISTS user_memory (
  memory_id   TEXT PRIMARY KEY,
  student_id  TEXT NOT NULL REFERENCES student(student_id),
  memory_type TEXT NOT NULL,     -- goal / weakness / preference（FR-038）
  memory_key  TEXT NOT NULL,     -- 同类记忆的去重键，如 "python_basics"
  content     TEXT NOT NULL,
  embedding   TEXT,              -- 向量（JSON 数组），第 11 部分写入
  confidence  REAL NOT NULL DEFAULT 1.0,   -- 置信度，低于阈值不写稳定记忆（BR-013）
  is_active   INTEGER NOT NULL DEFAULT 1,  -- 软删除
  updated_at  TEXT NOT NULL,
  created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_mem_student_type ON user_memory(student_id, memory_type, is_active);

-- U08/M2：活跃记忆唯一索引（部分索引：仅约束 is_active=1 的行，软删历史不受影响）。
-- 唯一键必须含 student_id，防止跨学生误合并；命名约定见 PLAN 第 7 节。
-- 注意：已有数据的旧库必须先执行 scripts/migrate_001_memory_unique.py
-- 清理重复活跃记忆后再建此索引（否则建索引会因重复失败）。
CREATE UNIQUE INDEX IF NOT EXISTS uq_user_memory_student_type_key
  ON user_memory(student_id, memory_type, memory_key)
  WHERE is_active = 1;

-- ============ 工程化补充表 ============
-- ① 结构化需求持久化（FR-003 需求修改需要落地）
CREATE TABLE IF NOT EXISTS requirement (
  requirement_id TEXT PRIMARY KEY,
  student_id     TEXT NOT NULL REFERENCES student(student_id),
  learning_goal  TEXT NOT NULL,
  current_level  TEXT NOT NULL,
  target_date    TEXT NOT NULL,
  daily_minutes  INTEGER NOT NULL,
  weak_topics    TEXT,             -- JSON 数组
  status         TEXT NOT NULL DEFAULT 'active',  -- active / superseded
  raw_input      TEXT,             -- 学生原话，便于追溯
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL
);

-- ② 草稿计划（BR-007：确认前不得作为正式学习安排）
CREATE TABLE IF NOT EXISTS draft_plan (
  draft_id       TEXT PRIMARY KEY,
  student_id     TEXT NOT NULL REFERENCES student(student_id),
  requirement_id TEXT,
  payload        TEXT NOT NULL,    -- 计划 JSON（Pydantic 导出）
  warnings       TEXT,             -- 业务校验告警（BR-002/003）
  created_at     TEXT NOT NULL
);

-- ③ 记忆变更留痕（FR-040「目标可覆盖旧目标但需留痕」）
CREATE TABLE IF NOT EXISTS memory_event (
  event_id    TEXT PRIMARY KEY,
  memory_id   TEXT NOT NULL,
  student_id  TEXT NOT NULL,
  action      TEXT NOT NULL,     -- create / update / keep / ignore / delete
  old_content TEXT,
  new_content TEXT,
  reason      TEXT,
  created_at  TEXT NOT NULL
);

-- ④ 审计日志（NFR-004 / BR-014）
CREATE TABLE IF NOT EXISTS audit_log (
  log_id     TEXT PRIMARY KEY,
  student_id TEXT,
  actor      TEXT,               -- student / teacher / system / llm
  action     TEXT NOT NULL,      -- tool_call / task_status_change / memory_update / ...
  target     TEXT,
  detail     TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_student ON audit_log(student_id, created_at);
-- ⑤ 模型配置（PLAN_AI导师界面升级 2.1：AI 导师自配模型，第 12 张表）
-- api_key 服务端存储，API 层只回显脱敏值（sk-**** + 末 4 位），永不返回完整 key。
-- 已有数据的库需执行 scripts/migrate_003_model_config.py 建表（幂等）。
CREATE TABLE IF NOT EXISTS model_config (
  config_id   TEXT PRIMARY KEY,
  student_id  TEXT NOT NULL REFERENCES student(student_id),
  name        TEXT NOT NULL,     -- 显示名，如「DeepSeek-V3」
  model_name  TEXT NOT NULL,     -- 模型名，如 deepseek-chat / qwen-max
  base_url    TEXT NOT NULL,     -- OpenAI 兼容接口地址
  api_key     TEXT NOT NULL,     -- 服务端存储，接口脱敏回显
  is_active   INTEGER NOT NULL DEFAULT 0,  -- 当前选中（每学生最多 1 条 True）
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL
);

-- is_active 唯一性：部分唯一索引，仅约束 is_active=1 的行（与 user_memory 同一取舍）。
-- 切换 active 的「先清后设」事务逻辑在 Repo 层（ModelConfigRepo.set_active），
-- 此索引作为并发兜底。
CREATE UNIQUE INDEX IF NOT EXISTS uq_model_config_active
  ON model_config(student_id)
  WHERE is_active = 1;

-- ⑥ 消息附件（PLAN_对话能力升级 A01，第 13 张表）
-- 「先传后绑」：上传时 message_id 为 NULL，用户带附件发消息时在同一事务内
-- 回填绑定；chat 事务回滚时绑定一并回滚。filename 仅存原始文件名用于展示，
-- 磁盘路径只用 uuid 命名（防路径穿越）。
-- 已有数据的旧库需执行 scripts/migrate_005_attachments.py 建表（幂等）。
CREATE TABLE IF NOT EXISTS message_attachment (
  attachment_id TEXT PRIMARY KEY,
  student_id    TEXT NOT NULL REFERENCES student(student_id),
  message_id    TEXT,                     -- NULL = 已上传未绑定（先传后绑）
  filename      TEXT NOT NULL,            -- 原始文件名（仅展示，不参与磁盘命名）
  mime          TEXT NOT NULL,
  kind          TEXT NOT NULL,            -- image / document
  size          INTEGER NOT NULL,         -- 字节
  path          TEXT NOT NULL,            -- 服务端存储相对路径（uploads/{sid}/{uuid}{ext}）
  created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_att_student ON message_attachment(student_id, created_at);
CREATE INDEX IF NOT EXISTS idx_att_message ON message_attachment(message_id);
