# s04：钩子系统

## 教学内容

将横切关注点从智能体循环中提取到基于插件的钩子系统中。不再将权限检查和日志硬编码在循环内部，而是将它们变成注册的回调函数。

## 核心设计：事件驱动的可扩展性

```
用户输入查询
     │
     ▼
  trigger_hooks("UserPromptSubmit")   ← 可以拦截/修改
     │
     ▼
  LLM 调用
     │
     ▼
  （每个 tool_use 块）
     │
     ├── trigger_hooks("PreToolUse")   ← 权限、日志
     │       └── 返回非 None → 阻止执行
     ├── 执行工具
     └── trigger_hooks("PostToolUse")  ← 大输出检查
     │
     ▼
  trigger_hooks("Stop")               ← 统计、清理
```

需要注意的是：一个hook可以对应多个回调函数。例如PreToolUse事件可以对应permission_hook、log_hook、rate_limit_hook三个回调函数，
分别执行权限检查，日志记录，速率限制。
这就是hook的作用，有了hook，就不必把三个函数调用都直接放在主循环中。

## 设计决策

- **首个非 None 返回值胜出**：如果任何 pre-tool 钩子返回字符串，该字符串将成为工具结果并跳过执行。这就是权限钩子的工作方式。
- **钩子是注册的，而非依赖注入的**：`register_hook("PreToolUse", my_callback)`——简单而明确。无需复杂的 DI 框架。
- **四个事件已足够**：UserPromptSubmit、PreToolUse、PostToolUse、Stop。覆盖了整个生命周期，没有过度设计。
- **权限逻辑移至钩子中**：前一章的"三道门"权限系统现在只是一个 `PreToolUse` 钩子。智能体循环本身保持简洁。

## 尝试如下prompt

1. `Read the file README.md` (should pass directly, observe hook logs)
2. `Create a file called test.txt` (after creation, observe if PostToolUse fires)
3. `Delete all temporary files in /tmp` (bash + rm triggers permission hook)
