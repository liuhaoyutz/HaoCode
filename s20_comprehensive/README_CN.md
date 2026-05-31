# s20：综合智能体

## 教学内容

将前 19 个模块最终集成为一个单一、完整的编程智能体系统（约 1900 行）。

## 系统架构

```
┌─────────────────────────────────────────────────────────┐
│                     入口点                               │
│  CLI 输入循环 + cron 自动运行线程                        │
└──────────────────────┬──────────────────────────────────┘
                       │
         ┌─────────────▼─────────────┐
         │       智能体循环           │
         │  prepare_context() → LLM  │
         │  → hooks → tools → 重复   │
         └──────┬──────────┬─────────┘
                │          │
    ┌───────────▼──┐  ┌───▼────────────┐
    │   工具池     │  │   上下文管理    │
    │  内置 +      │  │   L1-L4 压缩   │
    │  MCP 工具    │  │   + 被动压缩   │
    └──────┬───────┘  └────────────────┘
           │
    ┌──────▼──────────────────────────┐
    │  基础设施                        │
    │  ┌──────────┐ ┌───────────────┐ │
    │  │ 任务     │ │ 后台任务      │ │
    │  │ （CRUD + │ │ （异步）      │ │
    │  │  依赖）  │ └───────────────┘ │
    │  └──────────┘ ┌───────────────┐ │
    │  ┌──────────┐ │ Cron          │ │
    │  │ 记忆     │ │ 调度器        │ │
    │  └──────────┘ └───────────────┘ │
    │  ┌──────────┐ ┌───────────────┐ │
    │  │ 技能     │ │ 工作树        │ │
    │  └──────────┘ └───────────────┘ │
    │  ┌──────────┐ ┌───────────────┐ │
    │  │ 钩子 +   │ │ MessageBus    │ │
    │  │ 权限     │ │ + 协议        │ │
    │  └──────────┘ └───────────────┘ │
    └────────────────────────────────┘
```

## 集成组件

| 模块 | 功能 | 在 s20 中的体现 |
|--------|---------|----------------------|
| s01 | Agent Loop | `agent_loop()` — 核心迭代 |
| s02 | Tool Use | `BUILTIN_TOOLS` + `BUILTIN_HANDLERS` 调度 |
| s03 | Permission | `permission_hook()` 作为 PreToolUse 钩子 |
| s04 | Hooks | `HOOKS` 注册表 + `trigger_hooks()` |
| s05 | Todo Write | `todo_write` 工具 + `rounds_since_todo` 唠叨提醒 |
| s06 | Subagent | `spawn_subagent()` 通过 `task` 工具 |
| s07 | Skill Loading | `scan_skills()` + `load_skill()` 工具 |
| s08 | Context Compact | `prepare_context()` 包含全部 4 层 |
| s09 | Memory | `read_memory_index()` + 上下文注入 |
| s10 | System Prompt | `assemble_system_prompt()` |
| s11 | Error Recovery | `with_retry()` + `RecoveryState` |
| s12 | Task System | `Task` 数据类 + CRUD 工具 |
| s13 | Background Tasks | `start_background_task()` + `collect_background_results()` |
| s14 | Cron Scheduler | `schedule_job()` + `cron_scheduler_loop()` |
| s15 | Agent Teams | `MessageBus` + `spawn_teammate_thread()` |
| s16 | Team Protocols | `ProtocolState` + `pending_requests` |
| s17 | Autonomous Agents | `idle_poll()` + `scan_unclaimed_tasks()` |
| s18 | Worktree Isolation | `create_worktree()` + `bind_task_to_worktree()` |
| s19 | MCP Plugin | `MCPClient` + `assemble_tool_pool()` |

## 设计决策

- **线程安全**：`agent_lock` 序列化主智能体循环和 cron 自动运行。`background_lock` 保护共享的任务/结果字典。
- **工具池是动态的**：`assemble_tool_pool()` 每轮调用，不缓存。新 MCP 连接立即可用。
- **Cron 运行在独立的守护线程中**：`cron_autorun_loop()` 监控 cron 队列，即使用户没有输入任何内容也会触发任务。
- **单文件、非包结构**：尽管约 1900 行，一切都在一个文件中。这是为了教育格式有意为之——读者可以从头到尾追踪完整系统流程。

## 尝试如下prompt

1. `Create a todo list for inspecting this repo, then list Python files`
2. `Connect to the docs MCP server and search for agent loop`
3. `Create two tasks, create worktrees for them, then spawn alice and bob. Ask them to submit plans before claiming tasks.`
4. `remind me of the meeting in 3 minutes.`
5. `Run npm install in the background and continue reading README.md`
