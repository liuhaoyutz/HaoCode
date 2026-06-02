# s06: Subagent

## What It Teaches

Delegating work to sub-agents with isolated context. The parent agent can spawn a subagent that works independently and returns only a final summary — the intermediate tool calls are invisible to the parent.

## Key Design: Context Isolation

```
Parent agent
  │
  ├── spawn_subagent("Fix the auth bug")
  │       │
  │       ▼
  │   Subagent (fresh messages[])
  │       │ bash, read, write, edit, glob
  │       │ max 30 turns
  │       │
  │       ▼
  │   Returns: "Fixed by updating token expiry check"
  │
  ▼
  Parent continues with summary
```

Notes:
1. The system prompt instructs the LLM to call the `task` tool to create subagents for handling complex tasks in chunks.
2. The `task` tool's handler function `spawn_subagent` has its own message list and loop, with a maximum of 30 rounds. Only the final message is returned to the main agent.

## Design Decisions

- **No recursive subagents**: The subagent's tool set deliberately excludes the `task` (spawn subagent) tool. Prevents unbounded recursion.
- **30-turn safety limit**: A hard cap on subagent rounds prevents infinite loops from consuming all resources.
- **Context isolation is the feature**: The subagent starts with a single user message. No parent conversation context is carried over. This keeps the parent's context clean and focused.
- **Only the final text matters**: The subagent loop collects text from the last assistant message and returns it. Tool calls and intermediate results are discarded.

## Try these prompts

1. `Use a subtask to find what testing framework this project uses` (sub-Agent reads files, main Agent receives only the conclusion)
2. `Delegate: read all .py files in agents/ and summarize what each one does`
3. `Use a task to create s06_subagent/example/string_tools.py with a slugify(text: str) function, then verify it from the parent agent`
