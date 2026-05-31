# s20: Comprehensive Agent

## What It Teaches

The final integration of all 19 previous modules into a single, complete coding agent system (~1900 lines).

## System Architecture

```
┌─────────────────────────────────────────────────────────┐
│                     Entry Point                         │
│  CLI input loop + cron autorun thread                   │
└──────────────────────┬──────────────────────────────────┘
                       │
         ┌─────────────▼─────────────┐
         │      Agent Loop           │
         │  prepare_context() → LLM  │
         │  → hooks → tools → repeat │
         └──────┬──────────┬─────────┘
                │          │
    ┌───────────▼──┐  ┌───▼────────────┐
    │  Tool Pool   │  │  Context Mgmt  │
    │  builtin +   │  │  L1-L4 compact │
    │  MCP tools   │  │  + reactive    │
    └──────┬───────┘  └────────────────┘
           │
    ┌──────▼──────────────────────────┐
    │  Infrastructure                 │
    │  ┌──────────┐ ┌───────────────┐ │
    │  │ Tasks    │ │ Background    │ │
    │  │ (CRUD +  │ │ Tasks (async) │ │
    │  │  deps)   │ └───────────────┘ │
    │  └──────────┘ ┌───────────────┐ │
    │  ┌──────────┐ │ Cron          │ │
    │  │ Memory   │ │ Scheduler     │ │
    │  └──────────┘ └───────────────┘ │
    │  ┌──────────┐ ┌───────────────┐ │
    │  │ Skills   │ │ Worktrees     │ │
    │  └──────────┘ └───────────────┘ │
    │  ┌──────────┐ ┌───────────────┐ │
    │  │ Hooks +  │ │ MessageBus    │ │
    │  │ Perms    │ │ + Protocols   │ │
    │  └──────────┘ └───────────────┘ │
    └────────────────────────────────┘
```

## Integrated Components

| Module | Feature | How It Appears in s20 |
|--------|---------|----------------------|
| s01 | Agent Loop | `agent_loop()` — core iteration |
| s02 | Tool Use | `BUILTIN_TOOLS` + `BUILTIN_HANDLERS` dispatch |
| s03 | Permission | `permission_hook()` as PreToolUse hook |
| s04 | Hooks | `HOOKS` registry + `trigger_hooks()` |
| s05 | Todo Write | `todo_write` tool + `rounds_since_todo` nag |
| s06 | Subagent | `spawn_subagent()` via `task` tool |
| s07 | Skill Loading | `scan_skills()` + `load_skill()` tool |
| s08 | Context Compact | `prepare_context()` with all 4 layers |
| s09 | Memory | `read_memory_index()` + context injection |
| s10 | System Prompt | `assemble_system_prompt()` |
| s11 | Error Recovery | `with_retry()` + `RecoveryState` |
| s12 | Task System | `Task` dataclass + CRUD tools |
| s13 | Background Tasks | `start_background_task()` + `collect_background_results()` |
| s14 | Cron Scheduler | `schedule_job()` + `cron_scheduler_loop()` |
| s15 | Agent Teams | `MessageBus` + `spawn_teammate_thread()` |
| s16 | Team Protocols | `ProtocolState` + `pending_requests` |
| s17 | Autonomous Agents | `idle_poll()` + `scan_unclaimed_tasks()` |
| s18 | Worktree Isolation | `create_worktree()` + `bind_task_to_worktree()` |
| s19 | MCP Plugin | `MCPClient` + `assemble_tool_pool()` |

## Design Decisions

- **Thread safety**: `agent_lock` serializes the main agent loop and cron autorun. `background_lock` protects shared task/result dictionaries.
- **Tool pool is dynamic**: `assemble_tool_pool()` is called every turn, not cached. New MCP connections are immediately usable.
- **Cron runs in a separate daemon thread**: `cron_autorun_loop()` monitors the cron queue and fires jobs even when the user hasn't typed anything.
- **Single-file, no package**: Despite ~1900 lines, everything is in one file. This is intentional for the educational format — the reader can follow the full system flow top to bottom.

## Try these prompts

1. `Create a todo list for inspecting this repo, then list Python files`
2. `Connect to the docs MCP server and search for agent loop`
3. `Create two tasks, create worktrees for them, then spawn alice and bob. Ask them to submit plans before claiming tasks.`
4. `remind me of the meeting in 3 minutes.`
5. `Run npm install in the background and continue reading README.md`
