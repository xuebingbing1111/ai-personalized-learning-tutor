"""migrate_003：新建 model_config 表 + active 部分唯一索引（PLAN_AI导师界面升级 M02）。

⚠️ 本脚本【只创建不自动执行】——真实库迁移由主理人在服务停止后统一执行。

幂等性：可重复执行——
  1. 建表用 CREATE TABLE IF NOT EXISTS，表已存在时跳过；
  2. 建索引用 CREATE UNIQUE INDEX IF NOT EXISTS，已存在时跳过。

表内容（与 db/orm.py 的 ModelConfig、db/schema.sql.sql 同步）：
  - model_config：学生自配模型配置（AI 导师对话用，api_key 服务端存储、
    接口只回显脱敏值 sk-**** + 末 4 位）；
  - uq_model_config_active：部分唯一索引（仅约束 is_active=1 的行），
    保证每学生同一时刻最多 1 条激活配置；切换的事务逻辑在 Repo 层。

用法：
  预演（只看不改）：  python scripts/migrate_003_model_config.py
  真正执行：          python scripts/migrate_003_model_config.py --yes
  指定库文件：        python scripts/migrate_003_model_config.py --db data/ai_tutor.db --yes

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

TABLE_DDL = """
CREATE TABLE IF NOT EXISTS model_config (
  config_id   TEXT PRIMARY KEY,
  student_id  TEXT NOT NULL REFERENCES student(student_id),
  name        TEXT NOT NULL,
  model_name  TEXT NOT NULL,
  base_url    TEXT NOT NULL,
  api_key     TEXT NOT NULL,
  is_active   INTEGER NOT NULL DEFAULT 0,
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL
);
"""

INDEX_DDL = """
CREATE UNIQUE INDEX IF NOT EXISTS uq_model_config_active
  ON model_config(student_id)
  WHERE is_active = 1;
"""


def table_exists(conn: sqlite3.Connection, table: str) -> bool:
    """检查表是否存在（幂等的关键：表已存在则不再建）。"""
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table,)).fetchall()
    return bool(rows)


def index_exists(conn: sqlite3.Connection, index: str) -> bool:
    """检查索引是否存在（幂等：索引已存在则不再建）。"""
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='index' AND name=?",
        (index,)).fetchall()
    return bool(rows)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="migrate_003：新建 model_config 表 + active 部分唯一索引（幂等）")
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
    # 备份提示：涉及建表/建索引，执行前必须备份
    print("[提醒] 执行前务必备份：copy "
          f"{db_path} {db_path}.bak")

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")

        need_table = not table_exists(conn, "model_config")
        need_index = not index_exists(conn, "uq_model_config_active")
        print(f"待建表 model_config：{'是' if need_table else '否（已存在，跳过）'}")
        print("待建索引 uq_model_config_active："
              f"{'是' if need_index else '否（已存在，跳过）'}")

        if args.yes:
            if need_table:
                conn.execute(TABLE_DDL)
                conn.commit()
                print("已创建表 model_config")
            if need_index:
                # 顺序：先表后索引（索引依赖表存在）
                conn.execute(INDEX_DDL)
                conn.commit()
                print("已创建索引 uq_model_config_active")
            if not (need_table or need_index):
                print("库已是目标状态，无需迁移")
            print("[完成] 迁移成功，可重复执行（幂等）")
        else:
            if need_table or need_index:
                print("[预演结束] 追加 --yes 执行上述变更")
            else:
                print("[预演结束] 库已是目标状态，无需迁移")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
