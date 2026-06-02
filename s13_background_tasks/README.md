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

1. Before executing a tool call in each loop iteration, `should_run_background` is called to determine whether a task should run in the background:
   (1) If `run_in_background` is `true`, the LLM explicitly requested background execution.
   (2) If the bash command contains any of `"install"`, `"build"`, `"test"`, `"deploy"`, `"compile"`,
      `"docker build"`, `"pip install"`, `"npm install"`,
      `"cargo build"`, `"pytest"`, or `"make"`,
      the task is placed in the background.
2. When a task is determined to run in the background, `start_background_task` is called, which creates a daemon thread via `threading.Thread(target=worker, daemon=True)` and executes the task in the `worker` function.
3. Each loop iteration calls `collect_background_results` to collect results from all completed background tasks, injecting background notifications + tool results into the message queue.

## Design Decisions

- **Auto-detection, not just opt-in**: Slow keywords (`install`, `build`, `test`, `deploy`, `compile`, `docker build`, `pip install`, etc.) trigger background execution automatically. The agent doesn't always know to ask.
- **Thread-safe result collection**: `background_lock` protects the shared `background_tasks` and `background_results` dictionaries.
- **Results arrive as structured notifications**: `<task_notification>` XML blocks with task_id, status, and summary. The model can parse these reliably.
- **Background tasks don't interrupt**: Results wait until the next turn's message construction. The agent never receives a mid-turn notification.

## Try these prompts

1. `Run pip list in the background and find all Python files in this directory`
2. `Run npm install (use run_in_background) and while waiting, read package.json`
3. `Create a task to setup the project, then run pip list in the background`
