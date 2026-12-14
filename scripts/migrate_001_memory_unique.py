"""migrate_001：user_memory 清理重复活跃记忆 + 建唯一索引（U09 / 缺陷 M2）。

⚠️ 本脚本【只创建不自动执行】——真实库迁移由主理人在服务停止后统一执行。
   未迁移前，U08 的部分唯一索引在含重复数据的旧库上无法创建（应用启动
   时 init_db/create_all 会因建索引失败而报错，属预期的 fail-fast）。

幂等性：可重复执行——
  1. 去重步骤按分组处理，无重复时零改动；
  2. 建索引用 CREATE UNIQUE INDEX IF NOT EXISTS，已存在时跳过。

重复处理策略：同一 (student_id, memory_type, memory_key) 分组内保留
updated_at 最新的一条活跃记忆，其余【软删除】（is_active=0）而非物理删除——
保留数据可追溯性（与 FR-040 留痕理念一致）。

用法：
  预演（只看不改）：  python scripts/migrate_001_memory_unique.py
  真正执行：          python scripts/migrate_001_memory_unique.py --yes
  指定库文件：        python scripts/migrate_001_memory_unique.py --db data/ai_tutor.db --yes

执行前请务必备份：copy data\\ai_tutor.db data\\ai_tutor.db.bak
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

INDEX_NAME = "uq_user_memory_student_type_key"
INDEX_DDL = (
    f"CREATE UNIQUE INDEX IF NOT EXISTS {INDEX_NAME} "
    "ON user_memory(student_id, memory_type, memory_key) WHERE is_active = 1;"
)


def find_groups_to_dedupe(conn: sqlite3.Connection) -> dict[tuple, list[str]]:
    """找出重复的活跃记忆分组。

    返回 {分组键: [需软删除的 memory_id 列表]}，每组保留排序最前（最新）的一条。

    排序规则：updated_at DESC -> created_at DESC -> memory_id DESC，
    即"更新时间最新者优先保留"；并列时以 created_at、memory_id 兜底保证稳定。
    """
    rows = conn.execute(
        """
        SELECT memory_id, student_id, memory_type, memory_key
        FROM user_memory
        WHERE is_active = 1
        ORDER BY student_id, memory_type, memory_key,
                 updated_at DESC, created_at DESC, memory_id DESC
        """
    ).fetchall()

    seen: set[tuple] = set()
    plan: dict[tuple, list[str]] = {}
    for memory_id, student_id, mtype, mkey in rows:
        group_key = (student_id, mtype, mkey)
        if group_key in seen:
            # 该组已保留最新一条，当前这条是重复项 -> 待软删除
            plan.setdefault(group_key, []).append(memory_id)
        else:
            seen.add(group_key)
    return plan


def index_exists(conn: sqlite3.Connection) -> bool:
    """检查唯一索引是否已存在（幂等的关键）。"""
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='index' AND name=?",
        (INDEX_NAME,)).fetchone()
    return row is not None


def main() -> int:
    parser = argparse.ArgumentParser(
        description="migrate_001：清理重复活跃记忆并建唯一索引（幂等）")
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
        print("[提醒] 执行前务必备份：copy "
              f"{db_path} {db_path}.bak")

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA busy_timeout=5000")
        plan = find_groups_to_dedupe(conn)
        dup_rows = sum(len(ids) for ids in plan.values())
        has_index = index_exists(conn)

        print(f"库文件：{db_path}")
        print(f"重复活跃记忆分组：{len(plan)} 组，共 {dup_rows} 条待软删除")
        print(f"唯一索引 {INDEX_NAME}：{'已存在' if has_index else '不存在，将创建'}")

        if args.yes:
            if plan:
                # 逐条软删除（is_active=0），保留数据可追溯
                for _key, memory_ids in plan.items():
                    for mid in memory_ids:
                        conn.execute(
                            "UPDATE user_memory SET is_active=0 WHERE memory_id=?",
                            (mid,))
                conn.commit()
                print(f"已软删除 {dup_rows} 条重复活跃记忆")
            if not has_index:
                conn.execute(INDEX_DDL)
                conn.commit()
                print(f"已创建唯一索引 {INDEX_NAME}")
            print("[完成] 迁移成功，可重复执行（幂等）")
        else:
            if plan or not has_index:
                print("[预演结束] 追加 --yes 执行上述变更")
            else:
                print("[预演结束] 库已是目标状态，无需迁移")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
