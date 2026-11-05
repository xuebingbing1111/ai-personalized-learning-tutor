"""长期记忆相关提示词（EDU-FR-019~024 + BR-013）。"""

PROMPTS = {
    # 1) 从对话/需求里抽取候选记忆（EDU-FR-019）
    "memory_extract": """分析下面这段学生相关文本，抽取值得长期记住的"稳定"信息。

抽取规则：
1. 只抽三类：
   goal       长期目标（如"想转行做数据分析师"）
   weakness   薄弱点（如"循环嵌套容易绕晕"）
   preference 学习偏好（如"喜欢晚上学、喜欢先看例子再学概念"）
2. ★ 跳过临时信息：当天的情绪、一次性的小问题、随口寒暄 —— 这些不写入长期记忆。
3. 每条给一个短 key（20字内，如"职业目标"）和完整 content。
4. 没有值得记的就输出空数组。

输出 JSON（只输出 JSON 本身）：
[{{"memory_type": "goal|weakness|preference", "memory_key": "短标签",
   "content": "完整描述", "confidence": 0.0到1.0}}]

文本：
\"\"\"
{text}
\"\"\"""",

    # 2) 新旧记忆冲突时如何取舍（EDU-FR-021）
    "memory_reconcile": """判断两条学生记忆是否冲突，新值是否应该覆盖旧值。

判断规则：
1. 同一 key 且语义矛盾 -> action=update（新的更可信/更新鲜时）
2. 同一 key 但只是旧值的细化/补充 -> action=update 合并语义
3. 新值明显是一次性/临时信息 -> action=ignore（BR-013）
4. 旧记忆明显过时（学生水平已变化）-> action=update
5. 完全不相关 -> action=keep

输出 JSON（只输出 JSON 本身）：
{{"action": "create|update|keep|ignore", "reason": "30字内理由",
  "merged_content": "action=update 时给合并后的完整内容，否则为 null"}}

旧记忆（{memory_type} / {memory_key}）：
\"\"\"{old_content}\"\"\"

新信息：
\"\"\"{new_content}\"\"\"""",
}
