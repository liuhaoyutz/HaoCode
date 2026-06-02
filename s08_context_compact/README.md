# s08: Context Compaction

## What It Teaches

Managing the inevitable: conversations grow too long for the model's context window. This module implements four layers of compression, plus an emergency fallback.

## Key Design: Four-Layer Defense

```
L1: snip_compact
│   When messages > 50: keep first 3 + last 47, insert "[snipped N messages]"
│   Cost: zero tokens. Effective for very old history.
│
L2: micro_compact
│   Keep only the K most recent tool results; replace older ones with placeholder.
│   Cost: zero tokens. Good for repeated reads of large files.
│
L3: tool_result_budget
│   If total tool output > 200KB, persist largest results to disk.
│   Cost: zero tokens (just I/O).
│
L4: compact_history
│   LLM summarizes the full conversation, starts fresh with the summary.
│   Cost: 1 extra API call. Used as last resort.
│
Emergency: reactive_compact
│   If API returns "prompt too long": summarize and keep last 5 messages.
```

Note: Before each LLM call, three layers of preprocessors are inserted (0 API calls: `tool_result_budget`, `snip_compact`, `micro_compact`). If tokens still exceed the threshold, an LLM summary is triggered (1 API call). If the API returns an error, emergency compaction clips the context.

## Design Decisions

- **Layers are ordered by cost**: L1-L3 are free (no API call). L4 costs one call. Emergency mode is triggered by failure, not speculation.
- **Tool results are the main culprit**: Tool output grows much faster than conversation. The micro_compact and budget layers specifically target tool results.
- **Transcripts are saved before compaction**: Every compaction writes a `.jsonl` transcript to disk. Nothing is silently lost.
- **Summary is LLM-generated**: L4 uses the model to summarize itself. This produces a higher-quality compact than heuristic truncation.

## Try these prompts

1. `Read the file README.md, then read code.py, then read s01_agent_loop/README.md` (read multiple files consecutively, observe L2 compressing old results)
2. `Read every file in s08_context_compact/` (read a large amount of content at once, observe L3 persisting to disk)
3. Chat for 20+ turns, observe whether `[auto compact]` or `[reactive compact]` appears
