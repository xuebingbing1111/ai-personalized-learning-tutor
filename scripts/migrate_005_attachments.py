"""migrate_005：幂等建表 message_attachment（PLAN_对话能力升级 A01）。

⚠️ 本脚本【只创建不自动执行】——真实库迁移由主理人在服务停止后统一执行。

幂等性：CREATE TABLE / CREATE INDEX 均带 IF NOT EXISTS，可重复执行
（重复跑不报 "table already exists" 错误）。

表结构（与 db/orm.py 的 MessageAttachment、db/schema.sql.sql 同步）：
  - attachment_id：TEXT 主键（att_ 前缀）
  - student_id：TEXT NOT NULL，FK → student（安全红线：一切查询双条件过滤）
  - message_id：TEXT NULL ——「先传后绑」：上传时为 NULL，
    chat 事务内回填绑定；chat 回滚时绑定随事务一并撤销
  - filename：原始文件名（仅展示用，磁盘路径只用 uuid 命名，防路径穿越）
  - mime / kind(image|document) / size(字节) / path(服务端相对路径) / created_at

用法：
  预演（只看不改）：  python scripts/migrate_005_attachments.py
  真正执行：          python scripts/migrate_005_attachments.py --yes
  指定库文件：        python scripts/migrate_005_attachments.py --db data/ai_tutor.db --yes

执行前务必备份：copy data\\ai_tutor.db data\\ai_tutor.db.bak
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

# 保证可直接以 `python scripts/xxx.py` 运行（项目根进入 sys.path 以复用统一配置）
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.config import settings  # noqa: E402

CREATE_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS message_attachment (
  attachment_id TEXT PRIMARY KEY,
  student_id    TEXT NOT NULL REFERENCES student(student_id),
  message_id    TEXT,
  filename      TEXT NOT NULL,
  mime          TEXT NOT NULL,
  kind          TEXT NOT NULL,
  size          INTEGER NOT NULL,
  path          TEXT NOT NULL,
  created_at    TEXT NOT NULL
)
"""

CREATE_INDEX_DDL = [
    "CREATE INDEX IF NOT EXISTS idx_att_student "
    "ON message_attachment(student_id, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_att_message "
    "ON message_attachment(message_id)",
]


def table_exists(conn: sqlite3.Connection, table: str) -> bool:
    """检查表是否存在（用于预演报告）。"""
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table,)).fetchone()
    return row is not None


def main() -> int:
    parser = argparse.ArgumentParser(
        description="migrate_005：幂等建表 message_attachment（消息附件，先传后绑）")
    parser.add_argument("--db", default=str(settings.db_file),
                        help="SQLite 库文件路径（默认取 .env 的 DB_PATH）")
    parser.add_argument("--yes", action="store_true",
                        help="真正执行变更；缺省为只读预演（dry-run）")
    args = parser.parse_args()

    db_path = Path(args.db).resolve()
    if not db_path.exists():
        print(f"[中止] 库文件不存在：{db_path}")
        return 1
    if not args.yes:
        print("[预演模式] 未做任何修改；确认无误后追加 --yes 执行")
    # 备份提示：涉及表结构变更，执行前必须备份
    print("[提醒] 执行前务必备份：copy "
          f"{db_path} {db_path}.bak")

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")

        exists = table_exists(conn, "message_attachment")
        print(f"待建表 message_attachment："
              f"{'否（已存在，跳过）' if exists else '是'}")

        if args.yes:
            conn.execute(CREATE_TABLE_DDL)
            for ddl in CREATE_INDEX_DDL:
                conn.execute(ddl)
            conn.commit()
            print("已建表 message_attachment + 索引 idx_att_student / idx_att_message")
            print("[完成] 迁移成功，可重复执行（幂等）")
        else:
            if exists:
                print("[预演结束] 库已是目标状态，无需迁移")
            else:
                print("[预演结束] 追加 --yes 执行上述变更")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
