# s04: Hook System

## What It Teaches

Extracting cross-cutting concerns from the agent loop into a plugin-based hook system. Instead of hardcoding permission checks and logging inside the loop, they become registered callbacks.

## Key Design: Event-Driven Extensibility

```
User types query
     │
     ▼
  trigger_hooks("UserPromptSubmit")   ← can intercept/modify
     │
     ▼
  LLM call
     │
     ▼
  (for each tool_use block)
     │
     ├── trigger_hooks("PreToolUse")   ← permission, logging
     │       └── return non-None → block execution
     ├── execute tool
     └── trigger_hooks("PostToolUse")  ← large output check
     │
     ▼
  trigger_hooks("Stop")               ← stats, cleanup
```

Note that a single hook event can have multiple registered callbacks. For example, the `PreToolUse` event can have three callbacks — `permission_hook`, `log_hook`, and `rate_limit_hook` — which handle permission checking, logging, and rate limiting respectively. This is the power of hooks: without them, all three function calls would have to be placed directly inside the main loop.

## Design Decisions

- **First non-None return wins**: If any pre-tool hook returns a string, that string becomes the tool result and execution is skipped. This is how permission hooks work.
- **Hooks are registered, not dependency-injected**: `register_hook("PreToolUse", my_callback)` — simple and explicit. No complex DI framework needed.
- **Four events are sufficient**: UserPromptSubmit, PreToolUse, PostToolUse, Stop. These cover the entire lifecycle without over-engineering.
- **Permission logic moved to hooks**: The previous chapter's three-gate permission system is now just a `PreToolUse` hook. The agent loop itself stays clean.

## Try these prompts

1. `Read the file README.md` (should pass directly, observe hook logs)
2. `Create a file called test.txt` (after creation, observe if PostToolUse fires)
3. `Delete all temporary files in /tmp` (bash + rm triggers permission hook)
