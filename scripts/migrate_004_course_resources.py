"""migrate_004：course 表幂等加列 resources（R03：课程关联外部教程链接）。

⚠️ 本脚本【只创建不自动执行】——真实库迁移由主理人在服务停止后统一执行。

幂等性：可重复执行——列不存在才 ALTER TABLE ADD COLUMN，
列已存在时跳过（重复跑不会报 duplicate column 错误）。

列内容（与 db/orm.py 的 Course.resources、db/schema.sql.sql 同步）：
  - resources：TEXT，存 JSON 字符串，
    结构：[{"name": "菜鸟 Python3 教程", "url": "https://..."}, ...]
  - 旧行该列为 NULL（加列默认值），由 db/seed_courses.py 幂等回填真实链接。

用法：
  预演（只看不改）：  python scripts/migrate_004_course_resources.py
  真正执行：          python scripts/migrate_004_course_resources.py --yes
  指定库文件：        python scripts/migrate_004_course_resources.py --db data/ai_tutor.db --yes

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

# 加列 DDL：SQLite ALTER TABLE ADD COLUMN 自 3.x 起不满足 IF NOT EXISTS，
# 故幂等靠「PRAGMA table_info 先查列是否存在」实现
ADD_COLUMN_DDL = "ALTER TABLE course ADD COLUMN resources TEXT"


def column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    """检查列是否存在（幂等的关键：列已存在则不再加）。"""
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    # PRAGMA table_info 行格式：(cid, name, type, notnull, dflt_value, pk)
    return any(row[1] == column for row in rows)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="migrate_004：course 表幂等加列 resources（外部教程链接 JSON）")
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
        conn.execute("PRAGMA busy_timeout=5000")

        need_column = not column_exists(conn, "course", "resources")
        print(f"待加列 course.resources："
              f"{'是' if need_column else '否（已存在，跳过）'}")

        if args.yes:
            if need_column:
                conn.execute(ADD_COLUMN_DDL)
                conn.commit()
                print("已添加列 course.resources (TEXT)")
                print("[提示] 迁移完成后请运行 db/seed_courses.py 回填教程链接")
            else:
                print("库已是目标状态，无需迁移")
            print("[完成] 迁移成功，可重复执行（幂等）")
        else:
            if need_column:
                print("[预演结束] 追加 --yes 执行上述变更")
            else:
                print("[预演结束] 库已是目标状态，无需迁移")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
