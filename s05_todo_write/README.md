# s05: Todo Write

## What It Teaches

Giving the agent a structured way to plan and track its own work. The `todo_write` tool lets the model maintain a task list, and the system nudges it to keep that list current.

## Key Design: Model-Managed Task List

```python
# Tool input
{
    "todos": [
        {"content": "Read config file", "status": "completed"},
        {"content": "Add new parameter", "status": "in_progress"},
        {"content": "Update tests", "status": "pending"}
    ]
}
```

The model itself decides what tasks to create and when to update their status. The system only provides the mechanism and occasional reminders.

Notes:
1. The system prompt instructs the LLM to use the `todo_write` tool to track progress when handling multi-step tasks.
2. Each task must have a `content` (task description) and a `status`. The status must be one of three predefined values (`pending`, `in_progress`, `completed`). Example:
```python
todos = [
    {"content": "Analyze the code", "status": "pending"},
    {"content": "Implement the feature", "status": "in_progress"},
    {"content": "Write tests", "status": "completed"}
]
```
3. The `run_todo_write` tool function: creates/updates the task list (both `content` and `status` are decided and returned by the LLM); persists the todos to `.tasks/current_todos.json`; and displays all current tasks with their statuses.

## Design Decisions

- **Nag reminder**: After every N rounds without a `todo_write` call, the system injects a reminder message into the conversation. This prevents the agent from forgetting to update its plan.
- **Status enum is strict**: Only `pending`, `in_progress`, `completed`. No custom statuses — simplicity ensures the agent uses it consistently.
- **Full replace, not patch**: Each `todo_write` call replaces the entire task list. This is deliberate — the model must restate everything, which keeps it aware of the full plan.
- **JSON persistence**: Todos are saved to `.tasks/current_todos.json`, but the agent doesn't directly read them. The tool is write-only by design.

## Try these prompts

1. `Refactor s05_todo_write/example/hello.py: add type hints, docstrings, and a main guard` (should list 3 steps first, then execute)
2. `Create a Python package under s05_todo_write/example/demo_pkg with __init__.py, utils.py, and tests/test_utils.py`
3. `Review Python files under s05_todo_write/example and fix any style issues`
