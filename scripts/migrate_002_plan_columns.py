"""migrate_002：learning_plan/learning_task 加列 + course_id 回填（U12/U15/U17/M4/M6）。

⚠️ 本脚本【只创建不自动执行】——真实库迁移由主理人在服务停止后统一执行。

幂等性：可重复执行——
  1. 加列前先查 PRAGMA table_info，列已存在则跳过（SQLite ADD COLUMN 不可重复）；
  2. course_id 回填只处理 course_id IS NULL 的行，已回填的行不会重复处理。

加列内容（与 db/schema.sql.sql、db/orm.py 同步）：
  - learning_plan.daily_minutes  INTEGER（可空：历史数据为 NULL，U12/M4）
  - learning_task.course_id      TEXT（可空：旧数据为 NULL 走降级，U15/M6）

course_id 回填策略（用户拍板）：
  按任务标题 substring 匹配课程名/课程 ID；【无法关联的行置 NULL】，
  不猜测关联——运行期对 NULL 的行走标题匹配降级，行为不变。

用法：
  预演（只看不改）：  python scripts/migrate_002_plan_columns.py
  真正执行：          python scripts/migrate_002_plan_columns.py --yes
  指定库文件：        python scripts/migrate_002_plan_columns.py --db data/ai_tutor.db --yes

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

# 列定义：(表名, 列名, DDL 片段)——与 ORM/schema.sql.sql 保持一致
COLUMNS: list[tuple[str, str, str]] = [
    ("learning_plan", "daily_minutes", "ALTER TABLE learning_plan ADD COLUMN daily_minutes INTEGER"),
    ("learning_task", "course_id", "ALTER TABLE learning_task ADD COLUMN course_id TEXT"),
]


def column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    """检查某表某列是否存在（幂等的关键：列已存在则不再 ADD COLUMN）。"""
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(row[1] == column for row in rows)


def load_courses(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """读取有效课程目录，返回 [(course_id, name), ...]（回填的匹配依据）。"""
    rows = conn.execute(
        "SELECT course_id, name FROM course WHERE status = 'active'").fetchall()
    return [(r[0], r[1]) for r in rows]


def match_course_id(title: str, courses: list[tuple[str, str]]) -> str | None:
    """按标题 substring 匹配课程（与运行期降级逻辑同规则）。

    匹配顺序：课程 ID 命中优先（更精确），其次课程名命中；
    多门课程命中时取目录顺序的第一门（与 resolve_plan_courses 的降级
    行为一致——它会把所有命中的课程都算进校验集合，这里只为回填取其一）。
    返回 None 表示无法关联（按拍板方案：置 NULL，保留降级，不猜测）。
    """
    for cid, _name in courses:
        if cid and cid in title:
            return cid
    for cid, name in courses:
        if name and name in title:
            return cid
    return None


def plan_backfill(conn: sqlite3.Connection,
                  courses: list[tuple[str, str]]) -> tuple[list[tuple[str, str]], int]:
    """生成回填计划：[(task_id, course_id)]，仅含能确定关联的 NULL 行。

    注意：列尚未添加时（dry-run 或执行顺序中先加列后回填前的预演），
    所有任务行都视为待回填候选。
    """
    if column_exists(conn, "learning_task", "course_id"):
        rows = conn.execute(
            "SELECT task_id, title FROM learning_task WHERE course_id IS NULL"
        ).fetchall()
    else:
        # 列还不存在：全部行都等价于 course_id IS NULL
        rows = conn.execute(
            "SELECT task_id, title FROM learning_task").fetchall()
    plan: list[tuple[str, str]] = []
    unmatched = 0
    for task_id, title in rows:
        cid = match_course_id(title or "", courses)
        if cid:
            plan.append((task_id, cid))
        else:
            unmatched += 1
    return plan, unmatched


def main() -> int:
    parser = argparse.ArgumentParser(
        description="migrate_002：learning_plan/learning_task 加列 + course_id 回填（幂等）")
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
    # 备份提示：迁移涉及表结构变更，执行前必须备份
    print("[提醒] 执行前务必备份：copy "
          f"{db_path} {db_path}.bak")

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA busy_timeout=5000")

        # ---- 第一步：加列（幂等：列已存在则跳过） ----
        to_add = [(t, c, ddl) for t, c, ddl in COLUMNS
                  if not column_exists(conn, t, c)]
        print("待添加列："
              + (", ".join(f"{t}.{c}" for t, c, _ in to_add) or "无（均已存在）"))

        # ---- 第二步：course_id 回填计划（只针对 NULL 行） ----
        courses = load_courses(conn)
        backfill, unmatched = plan_backfill(conn, courses)
        print(f"course_id 回填：{len(backfill)} 条可关联，"
              f"{unmatched} 条无法关联（将保持 NULL，运行期走标题匹配降级）")

        if args.yes:
            # 加列（注意顺序：必须先加列再回填，否则回填语句引用不存在的列）
            for _t, _c, ddl in to_add:
                conn.execute(ddl)
            if to_add:
                conn.commit()
                print(f"已添加 {len(to_add)} 列")
            # 回填：无法关联的行不动（保持 NULL），不猜测关联
            for task_id, cid in backfill:
                conn.execute(
                    "UPDATE learning_task SET course_id=? WHERE task_id=?",
                    (cid, task_id))
            conn.commit()
            print(f"已回填 course_id {len(backfill)} 条")
            print("[完成] 迁移成功，可重复执行（幂等）")
        else:
            if to_add or backfill:
                print("[预演结束] 追加 --yes 执行上述变更")
            else:
                print("[预演结束] 库已是目标状态，无需迁移")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
