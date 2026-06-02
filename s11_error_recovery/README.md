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

Notes:
1. LLM calls are wrapped in the `with_retry` function, which handles two error types during LLM invocation:
   - **429 (Rate Limit)**: The client is sending too many requests, exceeding account limits (e.g., requests per minute RPM or tokens per minute TPM).
   - **529 (Overloaded)**: The server is under heavy load and temporarily unable to process the request.
   For both errors, `retry_delay` calculates a wait duration before retrying, up to 10 retries. For 529 errors specifically, if the count exceeds 3, the system switches to a fallback model.
2. **Prompt too long errors**: `reactive_compact` is called, keeping only the last 5 messages. Only one attempt is made per conversation.
3. **max_tokens errors**: The LLM was cut off before finishing its output, having reached the max token limit. The default `max_tokens` is 8000. Upon encountering this error, `max_tokens` is set to 64000 and one more attempt is made. If the error still occurs, a `CONTINUATION_PROMPT` is injected asking the LLM to continue from where it left off, up to 3 continuations.

## Recovery Strategies

- **429 (Rate Limit)**: Exponential backoff with jitter (`base * 2^attempt + random`). Retry up to 3 times.
- **529 (Overloaded)**: Same backoff, but track consecutive 529s. If too many in a row, force through anyway.
- **max_tokens (stopped early)**: Escalate from 8000 to 16000 tokens. If still truncated, inject continuation prompt ("Continue from the previous response...").
- **Prompt too long**: Triggers `reactive_compact()` — summarize history, keep last 5 messages, retry. Only attempted once per conversation.

## Design Decisions

- **Retry with jitter**: `BASE_DELAY * 2^attempt + random(0, 25%)`. Without jitter, multiple retrying clients would synchronize and hammer the API in lockstep.
- **max_tokens escalation is gated**: Only escalate once per conversation. Infinite escalation would be a bug.
- **Continuation prompts keep state**: The continuation prompt tells the model not to repeat completed work. Without this, it would loop.

## Try these prompts

1. Ask the Agent to generate a very long piece of code, and observe whether it automatically continues after truncation (look for the `[max_tokens] escalating` log)
2. Read many files consecutively to bloat the context, and observe reactive compact
3. If you encounter 429/529, observe the exponential backoff log output
