# s18: Worktree Isolation

## What It Teaches

Isolated filesystem workspaces for each task using `git worktree`. Multiple agents can work on different tasks without file conflicts.

## Key Design: Git Worktree Management

```
Main working tree: ~/project/
Worktrees:          ~/project/.worktrees/{name}/

  Task: "fix-login"  → worktree "fix-login"  (branch: wt/fix-login)
  Task: "add-api"    → worktree "add-api"    (branch: wt/add-api)
  Task: "refactor"   → worktree "refactor"   (branch: wt/refactor)
```

## Design Decisions

- **Task-worktree binding**: `Task.worktree` field links a task to its worktree. When a teammate claims the task, it switches to that directory.
- **Name validation**: `validate_worktree_name()` enforces `^[A-Za-z0-9._-]{1,64}$`. Prevents path traversal and other injection attacks via worktree names.
- **Safe removal with uncommitted-changes check**: `remove_worktree()` refuses to delete if there are uncommitted files or unpushed commits. Use `discard_changes=true` to force.
- **Event logging**: All worktree operations (create, remove, keep) are logged to `.worktrees/events.jsonl` for audit trails.
- **Branch naming convention**: Worktrees use branch prefix `wt/{name}` to avoid collisions with feature branches.

## Try this prompt

`Create two tasks, then create worktrees for each (bind with task_id). Spawn alice and bob. Watch them auto-claim and work in isolated directories.`
