#!/usr/bin/env python3
"""
s05_todo_write_ollama_openai.py - TodoWrite Tool with Ollama + OpenAI SDK

在 s04 钩子系统基础上添加任务规划工具和提醒机制。

Changes from s04:
  + todo_write tool + run_todo_write() implementation
  + Nag reminder (inject reminder after 3 rounds without todo update)
  + SYSTEM prompt includes "plan before execute" guidance
  + rounds_since_todo counter in agent_loop

Usage:
    pip install openai python-dotenv
    ollama pull qwen3.6
    python s05_todo_write_ollama_openai.py

    # Optional: .env with OPENAI_BASE_URL=http://localhost:11434/v1
"""

import json
import os
import subprocess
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

from openai import OpenAI
from dotenv import load_dotenv

load_dotenv(override=True)

# ========== 配置本地 Ollama（OpenAI SDK）==========
# OpenAI接口的base_url必须带"v1"，SDK不会自动补上"v1"
base_url = os.getenv("OPENAI_BASE_URL") or "http://localhost:11434/v1"
client = OpenAI(base_url=base_url, api_key=os.getenv("OPENAI_API_KEY") or "ollama")
MODEL = os.getenv("MODEL_ID", "qwen3.6")  # 使用原来的 qwen3.6
WORKDIR = Path.cwd()
TASKS_DIR = WORKDIR / ".tasks"
TASKS_DIR.mkdir(exist_ok=True)

# s05 change: SYSTEM prompt adds planning guidance
SYSTEM = (
    f"You are a coding agent at {WORKDIR}. "
    "IMPORTANT RULES:\n"
    "1. For ANY task that requires more than one step, you MUST call todo_write FIRST.\n"
    "2. Do NOT execute any other tools before creating a todo list.\n"
    "3. Update todo status after completing each task.\n"
    "4. Use todo_write even for seemingly simple multi-step tasks.\n"
    "\nExample workflow:\n"
    "- Step 1: Call todo_write to create task list\n"
    "- Step 2: Execute first task\n"
    "- Step 3: Update todo status\n"
    "- Step 4: Continue with remaining tasks\n"
    "\nAvailable statuses: pending, in_progress, completed."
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
#  Tool Definitions (OpenAI format with new todo_write)
# ═══════════════════════════════════════════════════════════

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "bash",
            "description": "Run a shell command.",
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string"}},
                "required": ["command"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read file contents.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "limit": {"type": "integer"}
                },
                "required": ["path"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Write content to a file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"}
                },
                "required": ["path", "content"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "Replace exact text in a file once.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "old_text": {"type": "string"},
                    "new_text": {"type": "string"}
                },
                "required": ["path", "old_text", "new_text"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "glob",
            "description": "Find files matching a glob pattern.",
            "parameters": {
                "type": "object",
                "properties": {"pattern": {"type": "string"}},
                "required": ["pattern"]
            }
        }
    },
    # s05: new tool
    {
        "type": "function",
        "function": {
            "name": "todo_write",
            "description": "Create and manage a task list for your current coding session. "
                           "Use this to plan multi-step tasks. Status must be one of: "
                           "pending (not started), in_progress (currently working on), "
                           "completed (finished).",
            "parameters": {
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

def permission_hook(tool_name: str, arguments: dict):
    """PreToolUse: deny list check for OpenAI format"""
    if tool_name == "bash":
        command = arguments.get("command", "")
        for pattern in DENY_LIST:
            if pattern in command:
                print(f"\n\033[31m⛔ Blocked: '{pattern}'\033[0m")
                return "Permission denied by deny list"
    return None

def log_hook(tool_name: str, arguments: dict):
    """PreToolUse: log tool calls"""
    print(f"\033[90m[HOOK] PreToolUse: {tool_name}\033[0m")
    return None

def context_inject_hook(query: str):
    """UserPromptSubmit: log working directory"""
    print(f"\033[90m[HOOK] UserPromptSubmit: working in {WORKDIR}\033[0m")
    return None

def summary_hook(messages: list):
    """Stop: print tool call count for OpenAI format"""
    tool_count = 0
    for msg in messages:
        if msg.get("role") == "assistant" and msg.get("tool_calls"):
            tool_count += len(msg["tool_calls"])
        elif msg.get("role") == "tool":
            tool_count += 1
    print(f"\033[90m[HOOK] Stop: session used {tool_count} tool calls\033[0m")
    return None

# 注册钩子（OpenAI 格式使用不同的参数签名）
# 注意：OpenAI 版本的钩子签名是 (tool_name, arguments) 而不是 (block)
def permission_hook_adapter(tool_name: str, arguments: dict):
    return permission_hook(tool_name, arguments)

def log_hook_adapter(tool_name: str, arguments: dict):
    return log_hook(tool_name, arguments)

register_hook("UserPromptSubmit", context_inject_hook)
register_hook("PreToolUse", permission_hook_adapter)
register_hook("PreToolUse", log_hook_adapter)
register_hook("Stop", summary_hook)


# ═══════════════════════════════════════════════════════════
#  agent_loop — OpenAI SDK version with nag reminder
# ═══════════════════════════════════════════════════════════

class ToolCallContext:
    """工具调用上下文"""
    def __init__(self, tool_name: str, arguments: dict):
        self.tool_name = tool_name
        self.arguments = arguments
        self.start_time = datetime.now()

rounds_since_todo = 0  # 全局计数器

def agent_loop(messages: list, max_iterations: int = 10):
    """
    Agent 循环，集成任务规划提醒机制（OpenAI SDK 版本）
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
                rounds_since_todo = 0  # 重置计数器
            
            # 调用模型
            response = client.chat.completions.create(
                model=MODEL,
                messages=messages,
                tools=TOOLS,
                tool_choice="auto",
                max_tokens=4000,  # 降低 token 以节省显存
                temperature=0.7,
            )
            
            choice = response.choices[0]
            
            # 添加助手消息到历史
            messages.append(choice.message.model_dump(mode="json"))
            
            # 如果没有工具调用，触发 Stop hooks 并退出
            if not choice.message.tool_calls:
                trigger_hooks("Stop", messages)
                return
            
            # 处理工具调用
            rounds_since_todo += 1  # 每轮递增计数器
            results = []
            permission_denied = False
            
            for idx, tool_call in enumerate(choice.message.tool_calls):
                tool_name = tool_call.function.name
                arguments = json.loads(tool_call.function.arguments)
                
                # 如果已经拒绝，停止处理后续工具
                if permission_denied:
                    print(f"\n\033[33m⚠ SKIPPING {tool_name} - previous tool was denied\033[0m")
                    results.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": "Skipped: Previous tool was denied."
                    })
                    continue
                
                print(f"\n\033[36m🔧 Tool Call {idx + 1}: {tool_name}\033[0m")
                print(f"   Arguments: {json.dumps(arguments, ensure_ascii=False)[:200]}")
                
                # 权限检查
                blocked = trigger_hooks("PreToolUse", tool_name, arguments)
                if blocked:
                    permission_denied = True
                    print(f"\033[31m⛔ Tool blocked: {blocked}\033[0m")
                    results.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": str(blocked)
                    })
                    continue
                
                # 执行工具
                handler = TOOL_HANDLERS.get(tool_name)
                if handler:
                    try:
                        output = handler(**arguments)
                        print(f"\033[32m✓ Tool executed successfully\033[0m")
                        output_preview = str(output)[:300]
                        if output_preview:
                            print(f"   Output: {output_preview}{'...' if len(str(output)) > 300 else ''}")
                        
                        # s05: 当调用 todo_write 时重置计数器
                        if tool_name == "todo_write":
                            rounds_since_todo = 0
                            print(f"\033[90m[NAG] Counter reset after todo_write\033[0m")
                        
                    except Exception as e:
                        output = f"Error executing {tool_name}: {e}"
                        print(f"\033[31m✗ Execution failed: {e}\033[0m")
                else:
                    output = f"Unknown tool: {tool_name}"
                    print(f"\033[31m✗ Unknown tool\033[0m")
                
                results.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": output,
                })
            
            # 添加工具结果到历史
            if results:
                messages.extend(results)
            
            # 如果有权限被拒绝，停止本轮
            if permission_denied:
                print(f"\n\033[33m⚠ 权限被拒绝，停止本轮执行\033[0m")
                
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
            if content and isinstance(content, str):
                return content
    return ""


# ═══════════════════════════════════════════════════════════
#  Entry point
# ═══════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 70)
    print("s05: TodoWrite Tool with Ollama + OpenAI SDK")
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