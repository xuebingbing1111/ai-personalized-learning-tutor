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
  status        TEXT NOT NULL DEFAULT 'active'
);

CREATE TABLE IF NOT EXISTS learning_plan (
  plan_id    TEXT PRIMARY KEY,
  student_id TEXT NOT NULL REFERENCES student(student_id),
  goal       TEXT NOT NULL,
  start_date TEXT NOT NULL,
  end_date   TEXT NOT NULL,
  status     TEXT NOT NULL DEFAULT 'draft'   -- draft / formal / archived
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