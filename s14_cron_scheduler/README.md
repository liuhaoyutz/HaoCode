# s14: Cron Scheduler

## What It Teaches

Scheduled task execution using cron expressions. The agent can register recurring or one-shot jobs that fire at specified times.

## Key Design: Cron Engine

```python
@dataclass
class CronJob:
    id: str
    cron: str      # "*/5 * * * *" (standard 5-field)
    prompt: str    # What to inject when fired
    recurring: bool
    durable: bool  # Survives restart?
```

- **Cron expression parser**: Full 5-field parser supporting `*`, `*/N`, `,`, `-`, and exact values. No external library dependency.
- **Durable jobs**: Saved to `.scheduled_tasks.json` and reloaded at startup. Session-only jobs live in memory.
- **Per-minute matching**: The scheduler thread checks all jobs every second against the current minute marker to avoid double-firing.
- **One-shot auto-delete**: Non-recurring jobs are removed from the schedule after firing.

## Design Decisions

- **Custom parser over library**: Writing a cron parser from scratch keeps the project dependency-free and educational.
- **Marker-based firing**: `_last_fired[job_id] = minute_marker` prevents firing multiple times in the same minute.
- **Cron autorun**: A background thread monitors the cron queue and feeds fired jobs into the agent loop automatically, even during idle periods.

## Try these prompts

1. `Schedule a task to print the current date every 2 minutes`
2. `List all cron jobs`
3. `Create a one-shot reminder in 1 minute to check the build status`
4. `Cancel the recurring job and verify with list_crons`
