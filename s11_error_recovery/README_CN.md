# s11：错误恢复

## 教学内容

优雅地处理 API 故障。LLM API 是不可靠的——限流、过载和上下文长度错误是常态。此模块实现了重试策略和恢复机制。

## 核心设计：恢复状态机

```python
class RecoveryState:
    has_escalated: bool          # 已尝试更高的 max_tokens？
    recovery_count: int          # 已发送的续写提示次数
    consecutive_529: int         # 过载错误计数器
    has_attempted_reactive_compact: bool
    current_model: str
```

## 恢复策略

- **429（限流）**：带抖动的指数退避（`base * 2^attempt + random`）。最多重试 3 次。
- **529（过载）**：相同的退避策略，但追踪连续 529 次数。如果连续次数过多，强制继续。
- **max_tokens（过早停止）**：从 8000 升级到 16000 tokens。如果仍然截断，注入续写提示（"从之前的回复继续……"）。
- **Prompt too long**：触发 `reactive_compact()`——总结历史，保留最后 5 条消息，重试。每次对话只尝试一次。

## 设计决策

- **带抖动的重试**：`BASE_DELAY * 2^attempt + random(0, 25%)`。没有抖动，多个重试的客户端会同步并以步调一致地冲击 API。
- **max_tokens 升级是有节制的**：每次对话只升级一次。无限升级将是一个 bug。
- **续写提示保持状态**：续写提示告诉模型不要重复已完成的工作。没有这一点，它会陷入循环。

## 尝试如下prompt

1. Ask the Agent to generate a very long piece of code, and observe whether it automatically continues after truncation (look for the `[max_tokens] escalating` log)
2. Read many files consecutively to bloat the context, and observe reactive compact
3. If you encounter 429/529, observe the exponential backoff log output
