"""工具参数模型（EDU-FR-030：模型生成的工具参数须经结构与范围校验）。

LangChain 用这些模型生成 JSON Schema 送给模型，同时在执行前做一次 Pydantic 校验。
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from models.enums import TaskStatus


class GetCourseCatalogArgs(BaseModel):
    """按关键字/学习目标查询课程与先修要求。"""
    model_config = ConfigDict(extra="forbid")
    keyword: str = Field(..., min_length=1, max_length=50,
                         description="课程关键字或学习目标，如 'Python'、'数据分析'")


class GetStudentProfileArgs(BaseModel):
    """查询学生基础资料。"""
    model_config = ConfigDict(extra="forbid")
    student_id: str = Field(..., min_length=1, max_length=64, description="学生唯一标识")


class GetLearningProgressArgs(BaseModel):
    """查询学生当前计划、任务与完成率。"""
    model_config = ConfigDict(extra="forbid")
    student_id: str = Field(..., min_length=1, max_length=64, description="学生唯一标识")


class CreateLearningPlanArgs(BaseModel):
    """保存已通过业务校验的学习计划。"""
    model_config = ConfigDict(extra="forbid")
    student_id: str = Field(..., min_length=1, max_length=64)
    plan: dict[str, Any] = Field(..., description="符合 LearningPlanDraft 结构的计划对象")


class UpdateTaskStatusArgs(BaseModel):
    """更新任务状态并重算完成率。"""
    model_config = ConfigDict(extra="forbid")
    student_id: str = Field(..., min_length=1, max_length=64)
    task_id: str = Field(..., min_length=1, max_length=64)
    status: TaskStatus = Field(...,
                               description="not_started / in_progress / done / deferred")
