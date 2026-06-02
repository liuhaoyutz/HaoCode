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

Let's look more closely at Gate 2, which defines the following `PERMISSION_RULES`:
- For the `write_file` and `edit_file` tools: if the target file path is outside the workspace directory, return `"Writing outside workspace"`.
- For the `bash` tool: if the command contains any of the 3 strings `"rm "`, `"> /etc"`, or `"chmod 777"`, return `"Potentially destructive command"`.
- For the `bash` tool: if the command contains any of the 4 strings `"curl"`, `"wget"`, `"pip install"`, or `"npm install"`, return `"Downloading or installing packages"`.
- For the `write_file` and `edit_file` tools: if the target filename ends with `".pyc"`, `".exe"`, `".bin"`, or `".so"`, return `"Writing binary or compiled file"`.

If the tool the LLM requests matches one of these four cases, Gate 3 is triggered, requiring user confirmation before execution.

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
