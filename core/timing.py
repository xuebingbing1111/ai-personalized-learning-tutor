"""模型生成耗时单独统计（EDU-NFR-006）。"""
from __future__ import annotations

import time
from contextlib import contextmanager

from core.logging import get_logger

logger = get_logger(__name__)


@contextmanager
def timer(label: str, **extra):
    """用法：with timer("llm.chat", student_id=sid): ..."""
    start = time.perf_counter()
    try:
        yield
    finally:
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        logger.info("timer", extra={"label": label, "elapsed_ms": elapsed_ms, **extra})
