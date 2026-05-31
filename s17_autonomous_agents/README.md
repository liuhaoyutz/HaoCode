# s17: Autonomous Agents

## What It Teaches

Agents that self-manage their work lifecycle. When idle, they poll for new tasks and messages. This enables a "fire and forget" team model where the lead assigns tasks and teammates figure out what to do.

## Key Design: WORK/IDLE Lifecycle

```
     ┌──────────────────────────────────┐
     │                                  │
     ▼                                  │
  ┌──────┐    has inbox/task    ┌────┐  │
  │ IDLE │─────────────────────▶│WORK│  │
  └──────┘                      └────┘  │
     │                             │    │
     │ timeout (60s)               │ done (no more work)
     ▼                             │    │
  ┌──────────┐                     │    │
  │ SHUTDOWN │                     │    │
  └──────────┘                     └────┘
                                     │
                                     └──── (idle poll again)
```

## Design Decisions

- **`scan_unclaimed_tasks()`**: Finds pending, unowned tasks with satisfied dependencies. The teammate auto-claims the first one it finds.
- **Identity re-injection**: After context compaction, the teammate's identity message is re-inserted. Without this, the agent forgets who it is after a compact.
- **Polling, not push**: Teammates check every `IDLE_POLL_INTERVAL` (5s) for inbox messages and unclaimed tasks. This avoids the complexity of a notification system.
- **Worktree auto-switch**: When a teammate claims a task bound to a worktree, its `cwd` automatically switches to that worktree.

## Try this prompt

`Create 3 tasks on the board, then spawn alice and bob. Watch them auto-claim and work.`
