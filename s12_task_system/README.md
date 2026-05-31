# s12: Task System

## What It Teaches

A structured task management system with dependencies. Tasks move through a lifecycle (pending → in_progress → completed), and the system enforces dependency ordering.

## Key Design: Task Data Model

```python
@dataclass
class Task:
    id: str           # task_<timestamp>_<random>
    subject: str
    description: str
    status: str       # pending | in_progress | completed
    owner: str | None
    blockedBy: list[str]  # task IDs that must complete first
```

## Design Decisions

- **File-based persistence**: Each task is a `.tasks/task_xxx.json` file. No database dependency. Tasks survive restarts.
- **`can_start()` checks dependencies**: A task is only claimable when all tasks in `blockedBy` have `status == "completed"`.
- **Auto-unblock on completion**: When a task completes, the system scans for tasks that just became unblocked and reports them. This provides immediate feedback.
- **Ownership prevents conflicts**: Only one agent can claim a task. Once claimed, others see it as `in_progress` and skip it.
- **ID includes timestamp**: `task_<unix_ts>_<random>` — sortable by creation time, collision-resistant.

## Try these prompts

1. `Create tasks: setup database schema, create API endpoints (depends on schema), write tests (depends on endpoints), write docs (depends on schema)`
2. `List all tasks and their statuses`
3. `Claim the first unblocked task and complete it`
4. `List tasks again — which ones are now unblocked?`
