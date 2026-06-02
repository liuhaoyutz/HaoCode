# s08：上下文压缩

## 教学内容

管理不可避免的情况：对话增长超过模型的上下文窗口。此模块实现了四层压缩，外加紧急回退。

## 核心设计：四层防御

```
L1: snip_compact
│   当消息数 > 50：保留前 3 条 + 后 47 条，插入 "[snipped N messages]"
│   成本：零 tokens。对非常旧的历史记录有效。
│
L2: micro_compact
│   只保留最近 K 条 tool result；用占位符替换更早的结果。
│   成本：零 tokens。适用于大文件的重复读取。
│
L3: tool_result_budget
│   如果 tool output 总量 > 200KB，将最大结果持久化到磁盘。
│   成本：零 tokens（仅 I/O）。
│
L4: compact_history
│   LLM 总结整个对话，以摘要重新开始。
│   成本：1 次额外 API 调用。作为最后手段使用。
│
Emergency: reactive_compact
│   如果 API 返回 "prompt too long"：总结并保留最后 5 条消息。
```

注意：
每轮 LLM 调用前插入三层预处理器（0 API，tool_result_budget，snip_compact，micro_compact），token 仍超阈值时触发 LLM 摘要（1 API），API 报错时应急裁剪。

## 设计决策

- **按成本排序的层级**：L1-L3 免费（无需 API 调用）。L4 消耗一次调用。紧急模式由失败触发，而非猜测触发。
- **tool result 是主要元凶**：tool 输出增长速度远超对话。micro_compact 和 budget 层专门针对 tool result。
- **压缩前保存抄本**：每次压缩都将 `.jsonl` 抄本写入磁盘。不会有内容被默默丢弃。
- **摘要是 LLM 生成的**：L4 使用模型来总结自己。这比启发式截断产生更高质量的压缩结果。

## 尝试如下prompt

1. `Read the file README.md, then read code.py, then read s01_agent_loop/README.md` (read multiple files consecutively, observe L2 compressing old results)
2. `Read every file in s08_context_compact/` (read a large amount of content at once, observe L3 persisting to disk)
3. Chat for 20+ turns, observe whether `[auto compact]` or `[reactive compact]` appears
