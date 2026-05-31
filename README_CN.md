# HaoCode

一份从零开始构建 AI 编程智能体的分步指南。20 个渐进式模块，每个模块增加一项能力，最终构建出一个功能完备的智能体系统。

> **致谢**：本项目基于 shareAI-lab 的 [learn-claude-code](https://github.com/shareAI-lab/learn-claude-code) 开发。衷心感谢原作者的出色工作！

## 快速开始

### 使用 Ollama（本地模型）

1. 安装并启动 [Ollama](https://ollama.com/)，然后下载模型：

```bash
ollama pull qwen3.6
```

2. 设置环境变量并运行：

```bash
export ANTHROPIC_BASE_URL=http://localhost:11434
export OPENAI_BASE_URL=http://localhost:11434/v1
export MODEL_ID=qwen3.6

pip install openai anthropic python-dotenv httpx

# Anthropic SDK 变体
python s01_agent_loop/code_anthropic_api.py

# OpenAI SDK 变体
python s01_agent_loop/code_openai_api.py
```

### 使用云端 LLM 服务商

兼容 OpenAI 的服务：

```bash
export OPENAI_BASE_URL=https://api.deepseek.com
export OPENAI_API_KEY=your-key
export MODEL_ID=deepseek-v4-pro
python s01_agent_loop/code_openai_api.py
```

Anthropic SDK 变体：

```bash
export ANTHROPIC_BASE_URL=https://api.deepseek.com/anthropic
export ANTHROPIC_API_KEY=your-key
export MODEL_ID=deepseek-v4-pro
python s01_agent_loop/code_anthropic_api.py
```

> **注意**：Anthropic base URL 不能包含 `/v1`（SDK 会自动追加）。OpenAI base URL 必须包含 `/v1`。

## 架构

```
s01: Agent Loop ────────────────────────────── 核心循环模式
    │
s02: Tool Use ──────────────────────────────── 多工具调度
    │
s03: Permission ────────────────────────────── 三道门安全机制
    │
s04: Hooks ─────────────────────────────────── 事件驱动插件
    │
s05: Todo Write ────────────────────────────── 任务追踪
    │
s06: Subagent ──────────────────────────────── 上下文隔离的委托
    │
s07: Skill Loading ─────────────────────────── 双层知识注入
    │
s08: Context Compact ───────────────────────── 四层压缩
    │
s09: Memory ────────────────────────────────── 持久化跨会话记忆
    │
s10: System Prompt ─────────────────────────── 动态提示词组装
    │
s11: Error Recovery ────────────────────────── 重试 + 升级
    │
s12: Task System ───────────────────────────── 带依赖关系的任务管理
    │
s13: Background Tasks ──────────────────────── 异步慢操作
    │
s14: Cron Scheduler ────────────────────────── 定时任务执行
    │
s15: Agent Teams ───────────────────────────── 基于 MessageBus 的多智能体
    │
s16: Team Protocols ────────────────────────── 请求-响应协调
    │
s17: Autonomous Agents ─────────────────────── 自管理 WORK/IDLE 生命周期
    │
s18: Worktree Isolation ────────────────────── git worktree 沙箱
    │
s19: MCP Plugin ────────────────────────────── 动态工具发现
    │
s20: Comprehensive ─────────────────────────── 所有模块集成
```

每个模块都是自包含的，可以独立学习。每个模块都基于前一个模块构建，因此随着模块的推进，代码会逐步积累功能。

## 模块地图

| # | 模块 | 新增内容 | 核心洞察 |
|---|--------|------|-------------|
| 01 | Agent Loop | `bash` 工具 | `while stop_reason == "tool_use"` — 基本模式 |
| 02 | Tool Use | read, write, edit, glob | 调度表 + 路径沙箱 |
| 03 | Permission | 三道门安全检查 | 按成本排序的门控：拒绝列表 → 规则 → 用户询问 |
| 04 | Hooks | 插件事件 | 从主循环中提取的横切关注点 |
| 05 | Todo Write | 任务列表管理 | 模型自己规划工作；系统负责提醒 |
| 06 | Subagent | 上下文隔离的任务 | 每个子任务使用全新上下文；仅返回最终摘要 |
| 07 | Skill Loading | 按需知识加载 | 廉价目录始终加载；完整内容按需请求 |
| 08 | Context Compact | 四层压缩 | 免费层优先（截断、微压缩、预算）；LLM 摘要最后 |
| 09 | Memory | 持久化知识 | 基于主题的 markdown 文件 + 索引 |
| 10 | System Prompt | 动态组装 | 每轮从模块化段落重建提示词 |
| 11 | Error Recovery | 重试 + 升级 | 带抖动的指数退避；max_tokens 升级 |
| 12 | Task System | 依赖 + 生命周期 | `blockedBy` 依赖链；完成后自动解除阻塞 |
| 13 | Background Tasks | 异步执行 | 自动检测慢操作；结果以通知形式送达 |
| 14 | Cron Scheduler | 定时任务执行 | 自定义 5 字段 cron 解析器；持久化 + 会话级任务 |
| 15 | Agent Teams | 多智能体线程 | 基于文件的邮箱；守护线程中的智能体 |
| 16 | Team Protocols | 计划审批 + 关闭 | 带关联 ID 的请求-响应状态机 |
| 17 | Autonomous Agents | 自管理生命周期 | 空闲轮询任务 + 收件箱；WORK/IDLE/SHUTDOWN 状态 |
| 18 | Worktree Isolation | Git 沙箱 | 任务-工作树绑定；带变更检测的安全删除 |
| 19 | MCP Plugin | 动态工具发现 | `mcp__{server}__{tool}` 命名空间；每轮重建设工具池 |
| 20 | Comprehensive | 以上全部 | 线程安全；统一约 1900 行的智能体 |

## 设计哲学

- **每个文件自包含**。模块之间没有导入。你可以独立阅读任意模块。
- **每个模块提供两种 SDK 变体**：`code_anthropic_api.py` 和 `code_openai_api.py`。相同逻辑，不同 API——便于对比 SDK 设计。
- **渐进式复杂度**。早期模块约 100 行，后期模块随着功能积累达到约 2000 行。
- **无框架依赖**。唯一依赖是 LLM SDK 和 `python-dotenv`。其他一切——任务系统、cron 解析器、MessageBus、MCP 客户端——全部从零构建。
- **小而专注的工具**。每个工具只做一件事。复杂性在于组合（智能体循环），而非单个工具。

## 参考资料

- [learn-claude-code](https://github.com/shareAI-lab/learn-claude-code) — 启发 HaoCode 的原始项目

## 许可证

MIT
