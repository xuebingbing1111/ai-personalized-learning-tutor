"""prompts 包：import 时把各模块的 PROMPTS 注册进 registry。

（注册其实发生在 prompts.registry 的 import 里 —— 它 import 各提示词模块并合并。）
"""
