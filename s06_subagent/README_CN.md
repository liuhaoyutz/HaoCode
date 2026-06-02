# s06：子智能体

## 教学内容

将工作委托给具有隔离上下文的子智能体。父智能体可以派生子智能体，子智能体独立工作并仅返回最终摘要——中间的 tool call 对父智能体不可见。

## 核心设计：上下文隔离

```
父智能体
  │
  ├── spawn_subagent("修复认证 bug")
  │       │
  │       ▼
  │   子智能体（全新 messages[]）
  │       │ bash, read, write, edit, glob
  │       │ 最多 30 轮
  │       │
  │       ▼
  │   返回："通过更新 token 过期检查修复了问题"
  │
  ▼
  父智能体继续，只看到摘要
```

注意：
1、在系统提示词中，指示对于复杂任务，调用task工具创建subagent来分块执行。
2、task工具对应的工具函数spawn_subagent中有自己的消息列表和循环，最多循环30轮，只将最后一条的消息返回给main agent。

## 设计决策

- **禁止递归子智能体**：子智能体的工具集有意排除了 `task`（派生子智能体）工具。防止无界递归。
- **30 轮安全限制**：子智能体轮次的硬上限防止无限循环耗尽所有资源。
- **上下文隔离是核心特性**：子智能体从一条用户消息开始。不携带父对话的任何上下文。这使父智能体的上下文保持干净和专注。
- **只有最终文本重要**：子智能体循环收集最后一条 assistant 消息的文本并返回。tool call 和中间结果被丢弃。

## 尝试如下prompt

1. `Use a subtask to find what testing framework this project uses` (sub-Agent reads files, main Agent receives only the conclusion)
2. `Delegate: read all .py files in agents/ and summarize what each one does`
3. `Use a task to create s06_subagent/example/string_tools.py with a slugify(text: str) function, then verify it from the parent agent`
