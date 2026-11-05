"""受控枚举（SRS 第 6 章：关键字段使用受控枚举值，避免脏数据）。"""
from enum import Enum


class Role(str, Enum):
    STUDENT = "student"
    TEACHER = "teacher"
    SYSTEM = "system"


class TaskStatus(str, Enum):
    """EDU-FR-014：支持未开始、进行中、已完成、已延期。"""
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    DEFERRED = "deferred"


class PlanStatus(str, Enum):
    DRAFT = "draft"          # BR-007：未经确认的计划标记为草稿
    FORMAL = "formal"
    ARCHIVED = "archived"


class MemoryType(str, Enum):
    """EDU-FR-038：学习目标 / 知识薄弱项 / 回答偏好。"""
    GOAL = "goal"
    WEAKNESS = "weakness"
    PREFERENCE = "preference"


class MemoryAction(str, Enum):
    """EDU-FR-040：冲突时判断更新、保留或忽略。"""
    CREATE = "create"
    UPDATE = "update"
    KEEP = "keep"
    IGNORE = "ignore"
    DELETE = "delete"


TASK_STATUS_CN = {
    TaskStatus.NOT_STARTED: "未开始",
    TaskStatus.IN_PROGRESS: "进行中",
    TaskStatus.DONE: "已完成",
    TaskStatus.DEFERRED: "已延期",
}

MEMORY_TYPE_CN = {
    MemoryType.GOAL: "学习目标",
    MemoryType.WEAKNESS: "知识薄弱项",
    MemoryType.PREFERENCE: "回答偏好",
}
