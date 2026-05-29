# s11: Error Recovery

## What It Teaches

Graceful handling of API failures. LLM APIs are unreliable — rate limits, overloads, and context length errors are routine. This module implements retry strategies and recovery mechanisms.

## Key Design: Recovery State Machine

```python
class RecoveryState:
    has_escalated: bool          # tried higher max_tokens?
    recovery_count: int          # continuation prompts sent
    consecutive_529: int         # overload error counter
    has_attempted_reactive_compact: bool
    current_model: str
```

## Recovery Strategies

- **429 (Rate Limit)**: Exponential backoff with jitter (`base * 2^attempt + random`). Retry up to 3 times.
- **529 (Overloaded)**: Same backoff, but track consecutive 529s. If too many in a row, force through anyway.
- **max_tokens (stopped early)**: Escalate from 8000 to 16000 tokens. If still truncated, inject continuation prompt ("Continue from the previous response...").
- **Prompt too long**: Triggers `reactive_compact()` — summarize history, keep last 5 messages, retry. Only attempted once per conversation.

## Design Decisions

- **Retry with jitter**: `BASE_DELAY * 2^attempt + random(0, 25%)`. Without jitter, multiple retrying clients would synchronize and hammer the API in lockstep.
- **max_tokens escalation is gated**: Only escalate once per conversation. Infinite escalation would be a bug.
- **Continuation prompts keep state**: The continuation prompt tells the model not to repeat completed work. Without this, it would loop.
