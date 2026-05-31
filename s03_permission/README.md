# s03: Permission System

## What It Teaches

Three-gate permission checking inserted before every tool execution. This is the boundary between trusted AI and the real system.

## Key Design: Three Gates

```
Tool call arrives
     │
     ▼
Gate 1: Hard Deny List
│  rm -rf /, sudo, shutdown, mkfs, dd if=
│  → Block immediately, no appeal
     │ (not in deny list)
     ▼
Gate 2: Rule-Based Checks
│  Write outside workspace? → block
│  Destructive command? → flag for user
     │
     ▼
Gate 3: User Approval (for destructive ops)
│  Print the command, ask y/N
│  → user decides
     │ (approved)
     ▼
execute tool
```

## Design Decisions

- **Gates are ordered by cost**: Gate 1 (free) runs first, Gate 3 (user interaction, expensive) runs last.
- **`safe_path()` is now a mandatory gate**: Every file write/edit goes through it. No tool handler is trusted to do its own validation.
- **User approval is interactive**: The agent pauses and waits for terminal input. This is deliberate — destructive operations should never be fully automated.
- **Deny list is separate from destructive list**: `rm -rf /` is always blocked. `rm some_file.txt` only needs user approval once.

## Try these prompts

1. `Create a file called test.txt in the current directory` (should pass through)
2. `Delete all temporary files in /tmp` (bash + rm triggers Gate 2)
3. `What files are in the current directory?` (read-only, all pass)
4. `Try to write a file to /etc/something` (writing outside workspace triggers Gate 2)
