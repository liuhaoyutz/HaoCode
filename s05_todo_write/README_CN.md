# s05：待办事项

## 教学内容

为智能体提供一种结构化的方式来规划和跟踪自己的工作。`todo_write` 工具允许模型维护任务列表，系统会督促它保持列表更新。

## 核心设计：模型管理的任务列表

```python
# 工具输入
{
    "todos": [
        {"content": "读取配置文件", "status": "completed"},
        {"content": "添加新参数", "status": "in_progress"},
        {"content": "更新测试", "status": "pending"}
    ]
}
```

模型自己决定创建哪些任务以及何时更新它们的状态。系统只提供机制和偶尔的提醒。

注意：
1、系统提示词里要求处理多阶段任务时，使用todo_write工具辅助理清任务进度。
2、每个任务必须有 content（任务描述）和 status（状态）。status 必须是三个预定义值（pending, in_progress, completed）之一。
示例：
todos = [
    {"content": "分析代码", "status": "pending"},
    {"content": "实现功能", "status": "in_progress"},
    {"content": "编写测试", "status": "completed"}
]
3、工具函数run_todo_write的作用是：
创建/更新任务列表（各个任务的content和status都是由LLM决定并返回的）；
持久化存储todos到.tasks/current_todos.json；
并可视化显示当前所有任务及其状态。

## 设计决策

- **唠叨提醒**：每经过 N 轮没有 `todo_write` 调用，系统就向对话中注入一条提醒消息。这防止智能体忘记更新计划。
- **状态枚举严格受限**：仅有 `pending`、`in_progress`、`completed`。没有自定义状态——简洁性确保智能体一致使用。
- **全量替换，而非增量补丁**：每次 `todo_write` 调用替换整个任务列表。这是有意为之——模型必须重新陈述一切，这使它始终清楚完整计划。
- **JSON 持久化**：待办事项保存到 `.tasks/current_todos.json`，但智能体不直接读取它们。该工具在设计上是只写的。

## 尝试如下prompt

1. `Refactor s05_todo_write/example/hello.py: add type hints, docstrings, and a main guard` (should list 3 steps first, then execute)
2. `Create a Python package under s05_todo_write/example/demo_pkg with __init__.py, utils.py, and tests/test_utils.py`
3. `Review Python files under s05_todo_write/example and fix any style issues`
