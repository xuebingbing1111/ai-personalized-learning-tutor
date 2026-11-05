"""写入教学用课程目录（EDU-FR-005/006/007 的数据基础）。"""
import json

from db.orm import Course, SessionLocal, init_db

COURSES = [
    {"course_id": "c_py_01", "name": "Python 编程入门", "category": "编程基础",
     "total_minutes": 1200, "prerequisites": [],
     "chapters": [
         {"title": "环境搭建与第一个程序", "minutes": 60, "practice": "安装 Python 并打印 Hello World"},
         {"title": "变量与数据类型", "minutes": 120, "practice": "完成 10 道类型转换练习"},
         {"title": "条件与循环", "minutes": 180, "practice": "实现猜数字游戏"},
         {"title": "函数与模块", "minutes": 180, "practice": "把猜数字游戏拆成函数"},
         {"title": "列表与字典", "minutes": 180, "practice": "实现学生成绩统计"},
         {"title": "文件读写与异常", "minutes": 180, "practice": "读写 CSV 成绩单"},
     ]},
    {"course_id": "c_py_02", "name": "Python 面向对象与进阶", "category": "编程基础",
     "total_minutes": 900, "prerequisites": ["c_py_01"],
     "chapters": [
         {"title": "类与对象", "minutes": 180, "practice": "用类重构成绩统计"},
         {"title": "继承与多态", "minutes": 180, "practice": "设计图形类继承体系"},
         {"title": "装饰器与生成器", "minutes": 240, "practice": "写一个计时装饰器"},
         {"title": "虚拟环境与包管理", "minutes": 120, "practice": "发布一个本地包"},
     ]},
    {"course_id": "c_sql_01", "name": "SQL 与数据库基础", "category": "数据",
     "total_minutes": 600, "prerequisites": [],
     "chapters": [
         {"title": "表设计与数据类型", "minutes": 120, "practice": "设计学生-课程表"},
         {"title": "增删改查", "minutes": 180, "practice": "完成 20 条 CRUD 练习"},
         {"title": "多表连接与聚合", "minutes": 180, "practice": "统计每门课平均分"},
         {"title": "索引与事务", "minutes": 120, "practice": "为慢查询加索引"},
     ]},
    {"course_id": "c_llm_01", "name": "LangChain 应用开发", "category": "人工智能",
     "total_minutes": 900, "prerequisites": ["c_py_01"],
     "chapters": [
         {"title": "模型初始化与提示词", "minutes": 180, "practice": "写一个角色提示词"},
         {"title": "结构化输出与 Pydantic", "minutes": 180, "practice": "抽取简历字段"},
         {"title": "工具调用 ToolCalling", "minutes": 180, "practice": "封装一个天气工具"},
         {"title": "LCEL 链式编排", "minutes": 180, "practice": "组合三步处理链"},
         {"title": "记忆与向量检索", "minutes": 180, "practice": "实现文档问答"},
     ]},
    {"course_id": "c_llm_02", "name": "LLM 应用工程化实战", "category": "人工智能",
     "total_minutes": 720, "prerequisites": ["c_llm_01"],
     "chapters": [
         {"title": "FastAPI 服务化", "minutes": 180, "practice": "把链包装成接口"},
         {"title": "异常处理与降级", "minutes": 180, "practice": "实现重试与兜底"},
         {"title": "长期记忆设计", "minutes": 180, "practice": "实现记忆冲突处理"},
         {"title": "测试与验收", "minutes": 180, "practice": "写 3 个验收测试"},
     ]},
    {"course_id": "c_eng_01", "name": "职场英语口语", "category": "语言",
     "total_minutes": 480, "prerequisites": [],
     "chapters": [
         {"title": "自我介绍与寒暄", "minutes": 120, "practice": "录制 1 分钟自我介绍"},
         {"title": "会议表达", "minutes": 180, "practice": "模拟一次项目例会"},
         {"title": "邮件与书面沟通", "minutes": 180, "practice": "写一封英文进度邮件"},
     ]},
    {"course_id": "c_math_01", "name": "数据分析数学基础", "category": "数学",
     "total_minutes": 600, "prerequisites": [],
     "chapters": [
         {"title": "描述统计", "minutes": 180, "practice": "计算一组数据的均值方差"},
         {"title": "概率基础", "minutes": 180, "practice": "用 Python 模拟抛硬币"},
         {"title": "线性代数初步", "minutes": 240, "practice": "实现矩阵乘法"},
     ]},
    {"course_id": "c_office_01", "name": "Excel 数据处理", "category": "办公",
     "total_minutes": 360, "prerequisites": [],
     "chapters": [
         {"title": "公式与函数", "minutes": 120, "practice": "用 VLOOKUP 做匹配"},
         {"title": "数据透视表", "minutes": 120, "practice": "做一份销售透视表"},
         {"title": "图表与可视化", "minutes": 120, "practice": "制作趋势图"},
     ]},
]


def main() -> None:
    init_db()
    with SessionLocal() as db:
        for c in COURSES:
            if db.get(Course, c["course_id"]):
                continue
            db.add(Course(
                course_id=c["course_id"], name=c["name"], category=c["category"],
                chapters=json.dumps(c["chapters"], ensure_ascii=False),
                prerequisites=json.dumps(c["prerequisites"], ensure_ascii=False),
                total_minutes=c["total_minutes"],
            ))
        db.commit()
    print(f"已写入/确认 {len(COURSES)} 门课程")


if __name__ == "__main__":
    main()
