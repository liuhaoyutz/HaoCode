#!/usr/bin/env python3
"""
s05_todo_write_ollama.py - TodoWrite Tool with Ollama + Anthropic API

在 s04 钩子系统基础上添加任务规划工具和提醒机制。

Changes from s04:
  + todo_write tool + run_todo_write() implementation
  + Nag reminder (inject reminder after 3 rounds without todo update)
  + SYSTEM prompt includes "plan before execute" guidance
  + rounds_since_todo counter in agent_loop

Usage:
    pip install anthropic python-dotenv httpx
    ollama pull qwen3.6
    python s05_todo_write_ollama.py

    # Optional: .env with ANTHROPIC_BASE_URL=http://localhost:11434
"""

import os
import subprocess
import json
import httpx
from pathlib import Path
from datetime import datetime

try:
    import readline
    readline.parse_and_bind('set bind-tty-special-chars off')
    readline.parse_and_bind('set input-meta on')
    readline.parse_and_bind('set output-meta on')
    readline.parse_and_bind('set convert-meta off')
except ImportError:
    pass

from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv(override=True)

# ========== 配置本地 Ollama（Anthropic SDK）==========
base_url = os.getenv("ANTHROPIC_BASE_URL", "http://localhost:11434")
# 移除可能误加的 /v1 后缀
if base_url.endswith("/v1"):
    base_url = base_url[:-3]
elif base_url.endswith("/v1/"):
    base_url = base_url[:-4]

# 创建客户端，配置 http_client 避免代理问题
client = Anthropic(
    base_url=base_url,
    api_key=os.getenv("ANTHROPIC_API_KEY") or "ollama",
    http_client=httpx.Client(proxy=None, trust_env=False)
)

MODEL = os.getenv("MODEL_ID", "qwen3.6")
WORKDIR = Path.cwd()
TASKS_DIR = WORKDIR / ".tasks"
TASKS_DIR.mkdir(exist_ok=True)

# s05 change: SYSTEM prompt adds planning guidance
SYSTEM = (
    f"You are a coding agent at {WORKDIR}. "
    "Before starting any multi-step task, use todo_write to plan your steps. "
    "Update status as you go. "
    "Available statuses: pending, in_progress, completed."
)
# ===================================================


# ═══════════════════════════════════════════════════════════
#  FROM s02-s04: Tool Implementations
# ═══════════════════════════════════════════════════════════

def safe_path(p: str) -> Path:
    """路径安全校验，防止访问工作目录外的文件"""
    path = (WORKDIR / p).resolve()
    if not path.is_relative_to(WORKDIR):
        raise ValueError(f"Path escapes workspace: {p}")
    return path


def run_bash(command: str) -> str:
    """执行 bash 命令"""
    try:
        r = subprocess.run(command, shell=True, cwd=WORKDIR,
                           capture_output=True, text=True, timeout=120)
        out = (r.stdout + r.stderr).strip()
        return out[:50000] if out else "(no output)"
    except subprocess.TimeoutExpired:
        return "Error: Timeout (120s)"
    except (FileNotFoundError, OSError) as e:
        return f"Error: {e}"


def run_read(path: str, limit: int | None = None) -> str:
    """读取文件内容"""
    try:
        lines = safe_path(path).read_text().splitlines()
        if limit and limit < len(lines):
            lines = lines[:limit] + [f"... ({len(lines) - limit} more lines)"]
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


def run_write(path: str, content: str) -> str:
    """写入文件内容"""
    try:
        file_path = safe_path(path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content)
        return f"Wrote {len(content)} bytes to {path}"
    except Exception as e:
        return f"Error: {e}"


def run_edit(path: str, old_text: str, new_text: str) -> str:
    """编辑文件（替换文本）"""
    try:
        file_path = safe_path(path)
        text = file_path.read_text()
        if old_text not in text:
            return f"Error: text not found in {path}"
        file_path.write_text(text.replace(old_text, new_text, 1))
        return f"Edited {path}"
    except Exception as e:
        return f"Error: {e}"


def run_glob(pattern: str) -> str:
    """搜索匹配模式的文件"""
    import glob as g
    try:
        results = []
        for match in g.glob(pattern, root_dir=WORKDIR):
            if (WORKDIR / match).resolve().is_relative_to(WORKDIR):
                results.append(match)
        return "\n".join(results) if results else "(no matches)"
    except Exception as e:
        return f"Error: {e}"


# ═══════════════════════════════════════════════════════════
#  NEW in s05: todo_write tool — plan only, no execution
# ═══════════════════════════════════════════════════════════

def run_todo_write(todos: list) -> str:
    """
    创建或更新任务列表
    
    参数:
        todos: 任务列表，每个任务包含 content 和 status 字段
               status 必须是 pending, in_progress, 或 completed
    
    返回:
        操作结果消息
    """
    # 验证必需字段
    for i, t in enumerate(todos):
        if "content" not in t or "status" not in t:
            return f"Error: todos[{i}] missing 'content' or 'status'"
        if t["status"] not in ("pending", "in_progress", "completed"):
            return f"Error: todos[{i}] has invalid status '{t['status']}'"
    
    # 保存到文件
    tasks_file = TASKS_DIR / "current_todos.json"
    tasks_file.write_text(json.dumps(todos, indent=2, ensure_ascii=False))
    
    # 可视化显示
    lines = ["\n\033[33m## Current Tasks\033[0m"]
    for t in todos:
        icon_map = {
            "pending": " ",
            "in_progress": "\033[36m▸\033[0m",
            "completed": "\033[32m✓\033[0m"
        }
        icon = icon_map[t["status"]]
        lines.append(f"  [{icon}] {t['content']}")
    
    print("\n".join(lines))
    return f"Updated {len(todos)} tasks"


# ═══════════════════════════════════════════════════════════
#  Tool Definitions (Anthropic format with new todo_write)
# ═══════════════════════════════════════════════════════════

TOOLS = [
    {
        "name": "bash",
        "description": "Run a shell command.",
        "input_schema": {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"]
        }
    },
    {
        "name": "read_file",
        "description": "Read file contents.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "limit": {"type": "integer"}
            },
            "required": ["path"]
        }
    },
    {
        "name": "write_file",
        "description": "Write content to a file.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"}
            },
            "required": ["path", "content"]
        }
    },
    {
        "name": "edit_file",
        "description": "Replace exact text in a file once.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old_text": {"type": "string"},
                "new_text": {"type": "string"}
            },
            "required": ["path", "old_text", "new_text"]
        }
    },
    {
        "name": "glob",
        "description": "Find files matching a glob pattern.",
        "input_schema": {
            "type": "object",
            "properties": {"pattern": {"type": "string"}},
            "required": ["pattern"]
        }
    },
    # s05: new tool
    {
        "name": "todo_write",
        "description": "Create and manage a task list for your current coding session. "
                       "Use this to plan multi-step tasks. Status must be one of: "
                       "pending (not started), in_progress (currently working on), "
                       "completed (finished).",
        "input_schema": {
            "type": "object",
            "properties": {
                "todos": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "content": {"type": "string", "description": "Task description"},
                            "status": {
                                "type": "string",
                                "enum": ["pending", "in_progress", "completed"],
                                "description": "Task status"
                            }
                        },
                        "required": ["content", "status"]
                    },
                    "description": "List of tasks with their status"
                }
            },
            "required": ["todos"]
        }
    }
]

TOOL_HANDLERS = {
    "bash": run_bash,
    "read_file": run_read,
    "write_file": run_write,
    "edit_file": run_edit,
    "glob": run_glob,
    "todo_write": run_todo_write,
}


# ═══════════════════════════════════════════════════════════
#  FROM s04: Hook System
# ═══════════════════════════════════════════════════════════

HOOKS = {"UserPromptSubmit": [], "PreToolUse": [], "PostToolUse": [], "Stop": []}

def register_hook(event: str, callback):
    """注册一个钩子函数"""
    if event in HOOKS:
        HOOKS[event].append(callback)
    else:
        raise ValueError(f"Unknown event: {event}")

def trigger_hooks(event: str, *args):
    """触发指定事件的所有钩子"""
    for callback in HOOKS[event]:
        result = callback(*args)
        if result is not None and event == "PreToolUse":
            return result
    return None


# s04 hooks (simplified for s05)
DENY_LIST = ["rm -rf /", "sudo", "shutdown", "reboot", "mkfs", "dd if="]

def permission_hook(block):
    """PreToolUse: deny list check"""
    if block.name == "bash":
        command = block.input.get("command", "")
        for pattern in DENY_LIST:
            if pattern in command:
                print(f"\n\033[31m⛔ Blocked: '{pattern}'\033[0m")
                return "Permission denied by deny list"
    return None

def log_hook(block):
    """PreToolUse: log tool calls"""
    print(f"\033[90m[HOOK] PreToolUse: {block.name}\033[0m")
    return None

def context_inject_hook(query: str):
    """UserPromptSubmit: log working directory"""
    print(f"\033[90m[HOOK] UserPromptSubmit: working in {WORKDIR}\033[0m")
    return None

def summary_hook(messages: list):
    """Stop: print tool call count"""
    tool_count = 0
    for m in messages:
        content = m.get("content")
        if isinstance(content, list):
            for b in content:
                if hasattr(b, 'type') and b.type == "tool_result":
                    tool_count += 1
                elif isinstance(b, dict) and b.get("type") == "tool_result":
                    tool_count += 1
    print(f"\033[90m[HOOK] Stop: session used {tool_count} tool calls\033[0m")
    return None

# 注册钩子
register_hook("UserPromptSubmit", context_inject_hook)
register_hook("PreToolUse", permission_hook)
register_hook("PreToolUse", log_hook)
register_hook("Stop", summary_hook)


# ═══════════════════════════════════════════════════════════
#  agent_loop — same as s04 + nag reminder counter
# ═══════════════════════════════════════════════════════════

rounds_since_todo = 0  # 全局计数器，跟踪自上次 todo 更新后的轮数

def agent_loop(messages: list, max_iterations: int = 15):
    """
    Agent 循环，集成任务规划提醒机制
    
    s05 新增功能：
    1. 当 rounds_since_todo >= 3 时注入提醒
    2. 调用 todo_write 时重置计数器
    """
    global rounds_since_todo
    iterations = 0
    
    try:
        while iterations < max_iterations:
            iterations += 1
            
            # s05: nag reminder — 如果模型3轮没有更新任务，注入提醒
            if rounds_since_todo >= 3 and messages:
                print(f"\n\033[33m⚠ [NAG] 已 {rounds_since_todo} 轮未更新任务列表\033[0m")
                messages.append({
                    "role": "user",
                    "content": "<reminder>Please update your todo list with the current progress. Use todo_write tool to mark completed tasks and update in_progress tasks.</reminder>"
                })
                rounds_since_todo = 0  # 重置计数器，避免重复提醒
            
            # 调用模型
            response = client.messages.create(
                model=MODEL,
                system=SYSTEM,
                messages=messages,
                tools=TOOLS,
                max_tokens=8000,
            )
            
            # 添加助手消息
            messages.append({"role": "assistant", "content": response.content})
            
            # 如果没有工具调用，触发 Stop hooks 并退出
            if response.stop_reason != "tool_use":
                trigger_hooks("Stop", messages)
                return
            
            # 处理工具调用
            rounds_since_todo += 1  # 每轮递增计数器
            results = []
            
            for block in response.content:
                if block.type != "tool_use":
                    continue
                
                print(f"\n\033[36m🔧 Tool Call: {block.name}\033[0m")
                
                # 权限检查
                blocked = trigger_hooks("PreToolUse", block)
                if blocked:
                    print(f"\033[31m⛔ Tool blocked: {blocked}\033[0m")
                    results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": str(blocked)
                    })
                    continue
                
                # 执行工具
                handler = TOOL_HANDLERS.get(block.name)
                if handler:
                    try:
                        output = handler(**block.input)
                        print(f"\033[32m✓ Tool executed successfully\033[0m")
                        output_preview = str(output)[:300]
                        if output_preview:
                            print(f"   Output: {output_preview}{'...' if len(str(output)) > 300 else ''}")
                        
                        # s05: 当调用 todo_write 时重置计数器
                        if block.name == "todo_write":
                            rounds_since_todo = 0
                            print(f"\033[90m[NAG] Counter reset after todo_write\033[0m")
                        
                    except Exception as e:
                        output = f"Error executing {block.name}: {e}"
                        print(f"\033[31m✗ Execution failed: {e}\033[0m")
                else:
                    output = f"Unknown tool: {block.name}"
                    print(f"\033[31m✗ Unknown tool\033[0m")
                
                results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": output
                })
            
            # 添加工具结果到历史
            if results:
                messages.append({"role": "user", "content": results})
            
        if iterations >= max_iterations:
            print(f"\033[33m⚠ 已达到最大迭代次数 ({max_iterations})，停止执行。\033[0m")
            trigger_hooks("Stop", messages)
            
    except Exception as e:
        print(f"\033[31m错误: {e}\033[0m")
        messages.append({"role": "assistant", "content": f"执行出错: {e}"})
        trigger_hooks("Stop", messages)


def extract_final_response(messages: list) -> str:
    """从对话历史中提取最终的文本响应"""
    for msg in reversed(messages):
        if msg["role"] == "assistant":
            content = msg.get("content")
            if isinstance(content, list):
                for block in content:
                    if hasattr(block, "type") and block.type == "text":
                        return block.text
                    elif isinstance(block, dict) and block.get("type") == "text":
                        return block.get("text", "")
            elif isinstance(content, str):
                return content
    return ""


# ═══════════════════════════════════════════════════════════
#  Entry point
# ═══════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 70)
    print("s05: TodoWrite Tool with Ollama + Anthropic API")
    print(f"API URL: {base_url}")
    print(f"Model: {MODEL}")
    print(f"Working Directory: {WORKDIR}")
    print("=" * 70)
    print("\n新增功能:")
    print("  📋 todo_write - 创建和管理任务列表")
    print("  ⏰ Nag Reminder - 3轮未更新任务自动提醒")
    print("  📊 任务状态: pending (待处理), in_progress (进行中), completed (已完成)")
    print("\n可用工具: bash, read_file, write_file, edit_file, glob, todo_write")
    print("输入问题，回车发送。输入 q 退出。\n")

    history = []
    
    while True:
        try:
            query = input("\033[36ms05 >> \033[0m")
        except (EOFError, KeyboardInterrupt):
            print("\n再见！")
            break
            
        if query.strip().lower() in ("q", "exit", ""):
            break
        
        # 触发 UserPromptSubmit hooks
        trigger_hooks("UserPromptSubmit", query)
        
        # 添加用户消息并运行 agent
        history.append({"role": "user", "content": query})
        agent_loop(history)
        
        # 显示最终响应
        final_response = extract_final_response(history)
        if final_response:
            print(f"\n\033[32m🤖 Assistant:\033[0m {final_response}")
        print()