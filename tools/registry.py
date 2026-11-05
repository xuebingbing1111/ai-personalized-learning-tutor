"""工具注册与统一分发（EDU-FR-029 / 030 / 031 + BR-005）。

★ 安全设计：dispatch() 的 student_id 参数永远由后端注入（当前登录学生），
  模型传什么都会被覆盖 —— 模型永远无法查询 / 修改其他学生的数据。
"""
from __future__ import annotations

import json
from typing import Any, Callable

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, ValidationError

from tools.course_tools import get_course_catalog_impl
from tools.plan_tools import create_learning_plan_impl
from tools.progress_tools import get_learning_progress_impl
from tools.student_tools import get_student_profile_impl
from tools.task_tools import update_task_status_impl

# 参数模型 + 实现 的注册表
from tools.schemas import (CreateLearningPlanArgs, GetCourseCatalogArgs,
                           GetLearningProgressArgs, GetStudentProfileArgs,
                           UpdateTaskStatusArgs)

REGISTRY: dict[str, tuple[type[BaseModel], Callable[..., Any]]] = {
    "get_course_catalog": (GetCourseCatalogArgs, get_course_catalog_impl),
    "get_student_profile": (GetStudentProfileArgs, get_student_profile_impl),
    "get_learning_progress": (GetLearningProgressArgs, get_learning_progress_impl),
    "create_learning_plan": (CreateLearningPlanArgs, create_learning_plan_impl),
    "update_task_status": (UpdateTaskStatusArgs, update_task_status_impl),
}


def dispatch(name: str, args: dict, student_id: str) -> str:
    """统一入口：校验参数 -> 强制覆盖 student_id -> 执行 -> 返回给模型的字符串。"""
    if name not in REGISTRY:
        return json.dumps({
            "success": False, "error": "UNKNOWN_TOOL",
            "message": f"工具 {name} 不存在，可用：{list(REGISTRY)}",
            "hint": "请只调用系统提供的工具",
        }, ensure_ascii=False)

    schema_cls, impl = REGISTRY[name]
    # 1) 结构与范围校验（FR-030）
    try:
        parsed = schema_cls.model_validate(args)
    except ValidationError as ve:
        return json.dumps({
            "success": False, "error": "INVALID_ARGUMENT",
            "message": "工具参数不合法",
            "detail": ve.errors(include_url=False).__repr__()[:500],
            "hint": "请检查参数格式后重试",
        }, ensure_ascii=False)

    # 2) 强制数据隔离（BR-005）：student_id 由后端注入，覆盖模型传入值
    if hasattr(parsed, "student_id"):
        parsed.student_id = student_id        # type: ignore[attr-defined]

    # 3) 执行（工具内部已兜底所有异常）
    result = impl(**parsed.model_dump())
    return result.to_observation()


def build_langchain_tools(student_id: str) -> list[StructuredTool]:
    """把注册表包装成 LangChain 工具（绑死当前学生，供 bind_tools 使用）。"""
    tools: list[StructuredTool] = []
    for name, (schema_cls, impl) in REGISTRY.items():
        def _make(nm: str, sc: type[BaseModel], im: Callable[..., Any]):
            def run(**kwargs) -> str:
                return dispatch(nm, kwargs, student_id)
            run.__name__ = nm
            run.__doc__ = (im.__doc__ or nm).strip()
            return StructuredTool.from_function(
                func=run, name=nm, description=run.__doc__, args_schema=sc)
        tools.append(_make(name, schema_cls, impl))
    return tools


TOOL_DESCRIPTIONS = {name: (impl.__doc__ or name).strip()
                     for name, (_, impl) in REGISTRY.items()}
