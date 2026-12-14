"""需求解析提示词（EDU-FR-001~003）。"""

PROMPTS = {
    "requirement_system": """你是一名严谨的学习需求分析助手。你的唯一任务是把学生的自然语言\
描述解析成结构化 JSON。

规则：
1. 只输出一个 JSON 对象，不要任何解释、不要 Markdown 代码块标记。
2. 输出字段（全部必填，缺失填 null，数组缺失填 []）：
   learning_goal: string     学习目标
   current_level: string     当前水平描述（如"零基础"）
   target_date: string|null  期望完成日期，格式 YYYY-MM-DD（原文没给就 null）
   daily_minutes: integer|null 每天可学习分钟数（没给就 null，禁止编造）
   weak_topics: string[]     薄弱/想加强的主题列表
3. ★ 只用原文中出现的信息。原文没说的字段一律 null/[]，绝对不允许猜测或编造。
4. 弱主题最多 5 条，每条不超过 20 字。

今天是 {today}。""",

    # U11/M3：previous_output 改名 model_previous_output —— 表意是
    # 「模型上一次的原始输出」而非学生原话（喂学生原话会让模型失去修复上下文）
    "requirement_repair": """你之前输出的 JSON 不符合要求。错误原因：
{errors}

你上一次的原始输出是：
{model_previous_output}

请重新输出修正后的完整 JSON 对象（同样只输出 JSON 本身，不要任何其他文字）：""",

    "requirement_user": """请解析以下学生自述：
\"\"\"
{raw_text}
\"\"\"""",
}
