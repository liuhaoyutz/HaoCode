# s13: Background Tasks

## What It Teaches

Running slow operations asynchronously without blocking the agent loop. Builds, tests, and installations run in background threads while the agent continues working.

## Key Design: Background Execution

```
Agent loop
  │
  ├── Should run in background?
  │     ├── run_in_background=true → yes
  │     └── matches slow keywords (install, build, test, deploy) → yes
  │
  ├── Start background thread
  │     └── Worker: execute command, save result
  │
  ├── Return placeholder: "[Background task bg_0001 started]"
  │
  └── (next turn)
        │
        ├── collect_background_results()
        │     └── Inject: "<task_notification> bg_0001 completed: ...</task_notification>"
        │
        ▼
      Agent sees notification, continues
```

## Design Decisions

- **Auto-detection, not just opt-in**: Slow keywords (`install`, `build`, `test`, `deploy`, `compile`, `docker build`, `pip install`, etc.) trigger background execution automatically. The agent doesn't always know to ask.
- **Thread-safe result collection**: `background_lock` protects the shared `background_tasks` and `background_results` dictionaries.
- **Results arrive as structured notifications**: `<task_notification>` XML blocks with task_id, status, and summary. The model can parse these reliably.
- **Background tasks don't interrupt**: Results wait until the next turn's message construction. The agent never receives a mid-turn notification.
