# HaoCode

A step-by-step guide to building an AI coding agent from scratch. 20 progressive modules, each adding one capability, culminating in a full-featured agent system.

> **Acknowledgments**: This project is based on [learn-claude-code](https://github.com/shareAI-lab/learn-claude-code) by shareAI-lab. Huge thanks to the original authors for their excellent work!

## Quick Start

### Using Ollama (local model)

1. Install and start [Ollama](https://ollama.com/), then download the model:

```bash
ollama pull qwen3.6
```

2. Set environment variables and run:

```bash
export ANTHROPIC_BASE_URL=http://localhost:11434
export OPENAI_BASE_URL=http://localhost:11434/v1
export MODEL_ID=qwen3.6

pip install openai anthropic python-dotenv httpx

# Anthropic SDK variant
python s01_agent_loop/code_anthropic_api.py

# OpenAI SDK variant
python s01_agent_loop/code_openai_api.py
```

### Using cloud LLM providers

OpenAI-compatible service:

```bash
export OPENAI_BASE_URL=https://api.deepseek.com
export OPENAI_API_KEY=your-key
export MODEL_ID=deepseek-v4-pro
python s01_agent_loop/code_openai_api.py
```

Anthropic SDK variant:

```bash
export ANTHROPIC_BASE_URL=https://api.deepseek.com/anthropic
export ANTHROPIC_API_KEY=your-key
export MODEL_ID=deepseek-v4-pro
python s01_agent_loop/code_anthropic_api.py
```

> **Note**: The Anthropic base URL must NOT include `/v1` (the SDK appends it automatically). The OpenAI base URL must include `/v1`.

## Architecture

```
s01: Agent Loop ────────────────────────────── core loop pattern
    │
s02: Tool Use ──────────────────────────────── multi-tool dispatch
    │
s03: Permission ────────────────────────────── 3-gate security
    │
s04: Hooks ─────────────────────────────────── event-driven plugins
    │
s05: Todo Write ────────────────────────────── task tracking
    │
s06: Subagent ──────────────────────────────── context-isolated delegation
    │
s07: Skill Loading ─────────────────────────── 2-layer knowledge injection
    │
s08: Context Compact ───────────────────────── 4-layer compression
    │
s09: Memory ────────────────────────────────── persistent cross-session memory
    │
s10: System Prompt ─────────────────────────── dynamic prompt assembly
    │
s11: Error Recovery ────────────────────────── retry + escalation
    │
s12: Task System ───────────────────────────── tasks with dependencies
    │
s13: Background Tasks ──────────────────────── async slow operations
    │
s14: Cron Scheduler ────────────────────────── scheduled job execution
    │
s15: Agent Teams ───────────────────────────── multi-agent via MessageBus
    │
s16: Team Protocols ────────────────────────── request-response coordination
    │
s17: Autonomous Agents ─────────────────────── self-managing WORK/IDLE lifecycle
    │
s18: Worktree Isolation ────────────────────── git worktree sandboxes
    │
s19: MCP Plugin ────────────────────────────── dynamic tool discovery
    │
s20: Comprehensive ─────────────────────────── all modules integrated
```

Each module is self-contained and can be studied independently. Each builds on the previous one, so the code accumulates features as you progress through the modules.

## Module Map

| # | Module | Adds | Key Insight |
|---|--------|------|-------------|
| 01 | Agent Loop | `bash` tool | `while stop_reason == "tool_use"` — the fundamental pattern |
| 02 | Tool Use | read, write, edit, glob | Dispatch table + path sandbox |
| 03 | Permission | 3-gate security check | Gates ordered by cost: deny list → rules → user prompt |
| 04 | Hooks | Plugin events | Cross-cutting concerns extracted from the main loop |
| 05 | Todo Write | Task list management | The model plans its own work; the system reminds it |
| 06 | Subagent | Context-isolated tasks | New context for each sub-task; only final summary returned |
| 07 | Skill Loading | Knowledge on demand | Cheap catalog always loaded; full content on explicit request |
| 08 | Context Compact | 4-layer compression | Free layers first (snip, micro, budget); LLM summary last |
| 09 | Memory | Persistent knowledge | Topic-based markdown files with an index |
| 10 | System Prompt | Dynamic assembly | Prompt rebuilt every turn from modular sections |
| 11 | Error Recovery | Retry + escalation | Exponential backoff with jitter; max_tokens escalation |
| 12 | Task System | Dependencies + lifecycle | `blockedBy` chains; auto-unblock on completion |
| 13 | Background Tasks | Async execution | Slow operations auto-detected; results arrive as notifications |
| 14 | Cron Scheduler | Timed job execution | Custom 5-field cron parser; durable + session jobs |
| 15 | Agent Teams | Multi-agent threads | File-based mailboxes; agents in daemon threads |
| 16 | Team Protocols | Plan approval + shutdown | Request-response state machine with correlation IDs |
| 17 | Autonomous Agents | Self-managing lifecycle | Idle polling for tasks + inbox; WORK/IDLE/SHUTDOWN states |
| 18 | Worktree Isolation | Git sandboxes | Task-worktree binding; safe removal with change detection |
| 19 | MCP Plugin | Dynamic tool discovery | `mcp__{server}__{tool}` namespacing; pool assembly each turn |
| 20 | Comprehensive | All of the above | Thread safety; unified ~1900-line agent |

## Design Philosophy

- **Each file is self-contained**. No imports between modules. You can read any module in isolation.
- **Two SDK variants per module**: `code_anthropic_api.py` and `code_openai_api.py`. Same logic, different APIs — useful for comparing SDK designs.
- **Progressive complexity**. Early modules are ~100 lines. Later modules reach ~2000 lines as features accumulate.
- **No frameworks**. The only dependencies are the LLM SDKs and `python-dotenv`. Everything else — task system, cron parser, MessageBus, MCP client — is built from scratch.
- **Small, focused tools**. Tools do one thing. Complexity lives in composition (the agent loop), not in individual tools.

## References

- [learn-claude-code](https://github.com/shareAI-lab/learn-claude-code) — The original project that inspired HaoCode

## License

MIT
