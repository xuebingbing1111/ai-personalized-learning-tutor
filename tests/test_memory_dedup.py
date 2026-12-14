"""U09：记忆唯一约束、并发去重与跨会话共享测试（缺陷 M2）。

验证的行为：
1. 并发去重：多线程并发对同一 (student, type, key) upsert → 最终只有 1 条活跃记忆；
2. 【用户点名核心】同一学生两个不同会话 → 长期记忆共享可见（按 student 维度存储，不绑会话）；
3. 不同学生同 key 不互相覆盖（隔离回归）。
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor


def test_concurrent_upsert_leaves_single_active_row(client, student):
    """用例1（并发去重）：8 个线程并发 upsert 同一维度，
    最终该维度必须只剩 1 条活跃记忆（唯一索引 + 原子 upsert 兜底）。"""
    from db.orm import SessionLocal
    from db.repositories import MemoryRepo

    def worker(i: int) -> None:
        # 每个线程独立会话，模拟真实并发请求（upsert 内部自带提交）
        with SessionLocal() as db:
            MemoryRepo.upsert(db, student_id=student["id"],
                              memory_type="weakness", memory_key="并发键",
                              content=f"第{i}次写入的内容", confidence=0.9)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(worker, range(8)))

    with SessionLocal() as db:
        rows = [m for m in MemoryRepo.list_of(db, student["id"], "weakness")
                if m.memory_key == "并发键"]
    assert len(rows) == 1, \
        f"并发 upsert 后应只剩 1 条活跃记忆，实际 {len(rows)} 条"


def test_memory_shared_across_sessions(client, student, fake_llm):
    """用例2（用户点名核心）：同一学生的会话 1 写入长期记忆，会话 2 检索命中。"""
    from db.orm import SessionLocal
    from db.repositories import MemoryRepo

    r = client.post("/api/v1/conversations", json={"title": "会话一"},
                    headers=student["headers"])
    sid1 = r.json()["data"]["session_id"]
    r2 = client.post("/api/v1/conversations", json={"title": "会话二"},
                     headers=student["headers"])
    sid2 = r2.json()["data"]["session_id"]
    assert sid1 != sid2, "必须是两个不同的会话"

    # 会话 1 上下文中写入长期记忆（记忆接口 = 按 student_id 存储，不绑会话）
    r3 = client.post("/api/v1/memory",
                     json={"memory_type": "goal", "memory_key": "学习目标",
                           "content": "三个月掌握 Python 并找到后端工作"},
                     headers=student["headers"])
    assert r3.status_code == 200, r3.text

    # 数据层直证：同一学生的活跃记忆只此一条，且不属于任何 session
    with SessionLocal() as db:
        rows = MemoryRepo.list_of(db, student["id"], "goal")
    assert len(rows) == 1

    # 会话 2 中对话：检索走 student 维度，与会话无关，必须命中。
    # 提问取记忆 content 的子串，保证关键词检索路径必然命中（FR-041 关键词路）。
    fake_llm["chat"].script("收到，我会围绕你的目标来辅导。")
    fake_llm["extract"].script_json([])
    r4 = client.post(f"/api/v1/conversations/{sid2}/chat",
                     json={"message": "并找到后端工作"},
                     headers=student["headers"])
    assert r4.status_code == 200, r4.text
    # 模型收到的上下文里必须包含会话 1 写入的记忆内容（作为 <memory> 数据块）
    flat = " ".join((m[1] if isinstance(m, tuple) else getattr(m, "content", str(m)))
                    for m in fake_llm["chat"].calls[0])
    assert "三个月掌握 Python" in flat, "会话 2 必须能看到会话 1 写入的长期记忆"


def test_same_key_different_students_isolated(client, student, student_b):
    """用例3（隔离回归）：不同学生用相同 memory_key 互不覆盖。"""
    from db.orm import SessionLocal
    from db.repositories import MemoryRepo

    for stu, content in ((student, "A 的薄弱点是循环"),
                         (student_b, "B 的薄弱点是装饰器")):
        r = client.post("/api/v1/memory",
                        json={"memory_type": "weakness", "memory_key": "薄弱点",
                              "content": content},
                        headers=stu["headers"])
        assert r.status_code == 200, r.text

    with SessionLocal() as db:
        a_rows = [m for m in MemoryRepo.list_of(db, student["id"], "weakness")
                  if m.memory_key == "薄弱点"]
        b_rows = [m for m in MemoryRepo.list_of(db, student_b["id"], "weakness")
                  if m.memory_key == "薄弱点"]
    # 各自恰好 1 条活跃记忆，内容互不串
    assert len(a_rows) == 1 and a_rows[0].content == "A 的薄弱点是循环"
    assert len(b_rows) == 1 and b_rows[0].content == "B 的薄弱点是装饰器"
