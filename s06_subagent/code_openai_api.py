#!/usr/bin/env python3
"""
s06_subagent_ollama_openai.py - Subagent with Ollama + OpenAI SDK

子代理机制：父代理可以委派子任务给子代理，子代理拥有全新的上下文，
只返回最终结果摘要，中间过程全部丢弃。

Features:
  + Parent agent with full tools (bash, read, write, edit, glob, todo_write, task)
  + Subagent with isolated context (fresh messages[])
  + Subagent cannot spawn sub-subagents (no task tool)
  + Safety limit: 30 turns per subagent
  + Nag reminder for todo updates

Usage:
    pip install openai python-dotenv
    ollama pull qwen3.6
    python s06_subagent_ollama_openai.py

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
# OpenAI接口的base_url必须带"v1"，SDK不会自动补上
base_url = os.getenv("OPENAI_BASE_URL") or "http://localhost:11434/v1"
client = OpenAI(base_url=base_url, api_key=os.getenv("OPENAI_API_KEY") or "ollama")
MODEL = os.getenv("MODEL_ID", "qwen3.6")
WORKDIR = Path.cwd()
TASKS_DIR = WORKDIR / ".tasks"
TASKS_DIR.mkdir(exist_ok=True)

# 父代理系统提示
SYSTEM = (
    f"You are a coding agent at {WORKDIR}. "
    "For complex sub-problems, use the task tool to spawn a subagent. "
    "Before starting any multi-step task, use todo_write to plan your steps. "
    "Update status as you go. "
    "Available statuses: pending, in_progress, completed."
)

# 子代理系统提示（不允许进一步委派）
SUB_SYSTEM = (
    f"You are a coding agent at {WORKDIR}. "
    "Complete the task you were given, then return a concise summary. "
    "Do not delegate further. Do not use todo_write or task tools. "
    "Focus only on the specific task described."
)
# ===================================================


# ═══════════════════════════════════════════════════════════
#  Tool Implementations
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


def run_todo_write(todos: list) -> str:
    """创建或更新任务列表"""
    for i, t in enumerate(todos):
        if "content" not in t or "status" not in t:
            return f"Error: todos[{i}] missing 'content' or 'status'"
        if t["status"] not in ("pending", "in_progress", "completed"):
            return f"Error: todos[{i}] has invalid status '{t['status']}'"
    
    tasks_file = TASKS_DIR / "current_todos.json"
    tasks_file.write_text(json.dumps(todos, indent=2, ensure_ascii=False))
    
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


def extract_text(content) -> str:
    """从消息内容中提取文本（OpenAI 格式）"""
    if not content:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        texts = []
        for block in content:
            if isinstance(block, dict):
                if block.get("type") == "text":
                    texts.append(block.get("text", ""))
            elif hasattr(block, "type") and block.type == "text":
                texts.append(getattr(block, "text", ""))
        return "\n".join(texts)
    return str(content)


# ═══════════════════════════════════════════════════════════
#  Tool Definitions (OpenAI format)
# ═══════════════════════════════════════════════════════════

# 基础工具（父代理和子代理共享）
BASE_TOOLS = [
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
    {
        "type": "function",
        "function": {
            "name": "todo_write",
            "description": "Create and manage a task list for your current coding session.",
            "parameters": {
                "type": "object",
                "properties": {
                    "todos": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "content": {"type": "string"},
                                "status": {"type": "string", "enum": ["pending", "in_progress", "completed"]}
                            },
                            "required": ["content", "status"]
                        }
                    }
                },
                "required": ["todos"]
            }
        }
    }
]

# 父代理工具（包含 task）
PARENT_TOOLS = BASE_TOOLS.copy()

# 子代理工具（不包含 todo_write 和 task）
SUBAGENT_TOOLS = [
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
                "properties": {"path": {"type": "string"}},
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
    }
]

# 工具处理器映射
TOOL_HANDLERS = {
    "bash": run_bash,
    "read_file": run_read,
    "write_file": run_write,
    "edit_file": run_edit,
    "glob": run_glob,
    "todo_write": run_todo_write,
}


# ═══════════════════════════════════════════════════════════
#  Subagent Implementation
# ═══════════════════════════════════════════════════════════

def spawn_subagent(description: str) -> str:
    """
    生成子代理，使用全新的上下文执行任务，只返回最终摘要
    
    参数:
        description: 子任务描述
        
    返回:
        子任务的最终结果摘要
    """
    print(f"\n\033[35m[Subagent spawned]\033[0m")
    print(f"\033[90mTask: {description[:200]}\033[0m")
    
    # 子代理拥有全新的消息历史
    messages = [
        {"role": "system", "content": SUB_SYSTEM},
        {"role": "user", "content": description}
    ]
    
    # 安全限制：最多 30 轮
    for turn in range(30):
        try:
            response = client.chat.completions.create(
                model=MODEL,
                messages=messages,
                tools=SUBAGENT_TOOLS,
                tool_choice="auto",
                max_tokens=4000,  # 降低 token 节省显存
                temperature=0.7,
            )
        except Exception as e:
            print(f"\033[31m[Subagent] API Error: {e}\033[0m")
            return f"Subagent failed: {e}"
        
        choice = response.choices[0]
        
        # 添加助手消息
        messages.append(choice.message.model_dump(mode="json"))
        
        # 如果没有工具调用，子代理完成任务
        if not choice.message.tool_calls:
            break
        
        # 执行工具调用
        results = []
        for tool_call in choice.message.tool_calls:
            tool_name = tool_call.function.name
            arguments = json.loads(tool_call.function.arguments)
            
            # 权限检查
            blocked = trigger_hooks_sub(tool_name, arguments)
            if blocked:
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
                    print(f"  \033[90m[sub] {tool_name}: {str(output)[:100]}\033[0m")
                except Exception as e:
                    output = f"Error: {e}"
                    print(f"  \033[31m[sub] {tool_name} failed: {e}\033[0m")
            else:
                output = f"Unknown tool: {tool_name}"
                print(f"  \033[31m[sub] Unknown tool: {tool_name}\033[0m")
            
            results.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": output
            })
        
        # 添加工具结果
        if results:
            messages.extend(results)
    
    # 提取最终结果
    result = extract_text(messages[-1].get("content", ""))
    
    # 如果最后一条消息没有文本，向前查找
    if not result:
        for msg in reversed(messages):
            if msg["role"] == "assistant":
                result = extract_text(msg.get("content", ""))
                if result:
                    break
    
    # 最终回退
    if not result:
        result = "Subagent completed but no text response."
    
    print(f"\033[35m[Subagent done]\033[0m")
    return result


# ═══════════════════════════════════════════════════════════
#  Hook System (simplified for OpenAI version)
# ═══════════════════════════════════════════════════════════

HOOKS = {"UserPromptSubmit": [], "PreToolUse": [], "PostToolUse": [], "Stop": []}

def register_hook(event: str, callback):
    if event in HOOKS:
        HOOKS[event].append(callback)
    else:
        raise ValueError(f"Unknown event: {event}")

def trigger_hooks(event: str, *args):
    for callback in HOOKS[event]:
        result = callback(*args)
        if result is not None and event == "PreToolUse":
            return result
    return None

def trigger_hooks_sub(tool_name: str, arguments: dict):
    """子代理的钩子触发（简化版）"""
    # 子代理也应用权限检查
    for pattern in DENY_LIST:
        if tool_name == "bash" and pattern in arguments.get("command", ""):
            print(f"\n\033[31m⛔ Blocked: '{pattern}'\033[0m")
            return "Permission denied"
    return None


# 权限配置
DENY_LIST = ["rm -rf /", "sudo", "shutdown", "reboot", "mkfs", "dd if="]

def permission_hook(tool_name: str, arguments: dict):
    """PreToolUse: deny list check"""
    if tool_name == "bash":
        command = arguments.get("command", "")
        for pattern in DENY_LIST:
            if pattern in command:
                print(f"\n\033[31m⛔ Blocked: '{pattern}'\033[0m")
                return "Permission denied by deny list"
    return None

def log_hook(tool_name: str, arguments: dict):
    """PreToolUse: log tool calls"""
    print(f"\033[90m[HOOK] {tool_name}\033[0m")
    return None

def context_inject_hook(query: str):
    """UserPromptSubmit: log working directory"""
    print(f"\033[90m[HOOK] UserPromptSubmit: working in {WORKDIR}\033[0m")
    return None

def summary_hook(messages: list):
    """Stop: print tool call count"""
    tool_count = 0
    for msg in messages:
        if msg.get("role") == "assistant" and msg.get("tool_calls"):
            tool_count += len(msg["tool_calls"])
        elif msg.get("role") == "tool":
            tool_count += 1
    print(f"\033[90m[HOOK] Stop: session used {tool_count} tool calls\033[0m")
    return None

# 注册钩子
register_hook("UserPromptSubmit", context_inject_hook)
register_hook("PreToolUse", permission_hook)
register_hook("PreToolUse", log_hook)
register_hook("Stop", summary_hook)


# ═══════════════════════════════════════════════════════════
#  Add task tool to parent
# ═══════════════════════════════════════════════════════════

PARENT_TOOLS.append({
    "type": "function",
    "function": {
        "name": "task",
        "description": "Launch a subagent to handle a complex subtask. Returns only the final conclusion. "
                       "Use this for tasks that require isolated context or can be done independently.",
        "parameters": {
            "type": "object",
            "properties": {
                "description": {
                    "type": "string",
                    "description": "Detailed description of the subtask for the subagent"
                }
            },
            "required": ["description"]
        }
    }
})

TOOL_HANDLERS["task"] = spawn_subagent


# ═══════════════════════════════════════════════════════════
#  agent_loop — OpenAI version with nag reminder
# ═══════════════════════════════════════════════════════════

rounds_since_todo = 0

def agent_loop(messages: list, max_iterations: int = 15):
    """
    父 Agent 循环，支持任务规划和子代理委派（OpenAI SDK 版本）
    """
    global rounds_since_todo
    iterations = 0
    
    try:
        while iterations < max_iterations:
            iterations += 1
            
            # nag reminder: 3 轮未更新任务提醒
            if rounds_since_todo >= 3 and messages:
                print(f"\n\033[33m⚠ [NAG] 已 {rounds_since_todo} 轮未更新任务列表\033[0m")
                messages.append({
                    "role": "user",
                    "content": "<reminder>Please update your todo list with the current progress. Use todo_write tool to mark completed tasks and update in_progress tasks.</reminder>"
                })
                rounds_since_todo = 0
            
            # 构建消息（包含系统提示）
            full_messages = [
                {"role": "system", "content": SYSTEM},
            ] + messages
            
            # 调用模型
            response = client.chat.completions.create(
                model=MODEL,
                messages=full_messages,
                tools=PARENT_TOOLS,
                tool_choice="auto",
                max_tokens=4000,
                temperature=0.7,
            )
            
            choice = response.choices[0]
            
            # 添加助手消息到历史
            messages.append(choice.message.model_dump(mode="json"))
            
            # 如果没有工具调用，结束
            if not choice.message.tool_calls:
                trigger_hooks("Stop", messages)
                return
            
            # 处理工具调用
            rounds_since_todo += 1
            results = []
            permission_denied = False
            
            for idx, tool_call in enumerate(choice.message.tool_calls):
                tool_name = tool_call.function.name
                arguments = json.loads(tool_call.function.arguments)
                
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
                        
                        # 重置计数器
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
    print("s06: Subagent with Ollama + OpenAI SDK")
    print(f"API URL: {base_url}")
    print(f"Model: {MODEL}")
    print(f"Working Directory: {WORKDIR}")
    print("=" * 70)
    print("\n新增功能:")
    print("  🚀 task - 委派子代理处理复杂子任务")
    print("  🔒 子代理拥有全新上下文，只返回摘要")
    print("  🛡️ 防止递归（子代理不能创建子子代理）")
    print("  ⏰ 30轮安全限制")
    print("\n可用工具:")
    print("  • bash, read_file, write_file, edit_file, glob")
    print("  • todo_write - 任务规划")
    print("  • task - 子代理委派")
    print("\n输入问题，回车发送。输入 q 退出。\n")

    history = []
    
    while True:
        try:
            query = input("\033[36ms06 >> \033[0m")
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