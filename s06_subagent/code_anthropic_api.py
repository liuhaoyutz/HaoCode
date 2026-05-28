#!/usr/bin/env python3
"""
s06_subagent_ollama.py - Subagent with Ollama + Anthropic API

子代理机制：父代理可以委派子任务给子代理，子代理拥有全新的上下文，
只返回最终结果摘要，中间过程全部丢弃。

Features:
  + Parent agent with full tools (bash, read, write, edit, glob, todo_write, task)
  + Subagent with isolated context (fresh messages[])
  + Subagent cannot spawn sub-subagents (no task tool)
  + Safety limit: 30 turns per subagent
  + Nag reminder for todo updates

Usage:
    pip install anthropic python-dotenv httpx
    ollama pull qwen3.6
    python s06_subagent_ollama.py

    # Optional: .env with ANTHROPIC_BASE_URL=http://localhost:11434
"""

import os
import subprocess
import json
import httpx
from pathlib import Path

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

# 父代理系统提示（包含子代理委派）
SYSTEM = (
    f"You are a coding agent at {WORKDIR}. "
    "For complex sub-problems, use the task tool to spawn a subagent. "
    "Before starting any multi-step task, use todo_write to plan your steps. "
    "Update status as you go."
)

# 子代理系统提示（不允许进一步委派）
SUB_SYSTEM = (
    f"You are a coding agent at {WORKDIR}. "
    "Complete the task you were given, then return a concise summary. "
    "Do not delegate further. Do not use todo_write or task tools."
)
# ===================================================


# ═══════════════════════════════════════════════════════════
#  FROM s02-s05: Tool Implementations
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
    """从消息内容块中提取文本"""
    if not isinstance(content, list):
        return str(content)
    texts = []
    for b in content:
        if hasattr(b, 'type') and b.type == "text":
            texts.append(getattr(b, "text", ""))
        elif isinstance(b, dict) and b.get("type") == "text":
            texts.append(b.get("text", ""))
    return "\n".join(texts)


# ═══════════════════════════════════════════════════════════
#  Parent Tools (包含 task 工具)
# ═══════════════════════════════════════════════════════════

PARENT_TOOLS = [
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
    {
        "name": "todo_write",
        "description": "Create and manage a task list for your current coding session.",
        "input_schema": {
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
]


# ═══════════════════════════════════════════════════════════
#  Subagent Tools (没有 task 和 todo_write，防止递归)
# ═══════════════════════════════════════════════════════════

SUBAGENT_TOOLS = [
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
            "properties": {"path": {"type": "string"}},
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
#  NEW in s06: Subagent Implementation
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
    messages = [{"role": "user", "content": description}]
    
    # 安全限制：最多 30 轮
    for turn in range(30):
        try:
            response = client.messages.create(
                model=MODEL,
                system=SUB_SYSTEM,
                messages=messages,
                tools=SUBAGENT_TOOLS,
                max_tokens=4000,  # 降低 token 节省显存
            )
        except Exception as e:
            print(f"\033[31m[Subagent] API Error: {e}\033[0m")
            return f"Subagent failed: {e}"
        
        # 添加助手消息
        messages.append({"role": "assistant", "content": response.content})
        
        # 如果没有工具调用，子代理完成任务
        if response.stop_reason != "tool_use":
            break
        
        # 执行工具调用
        results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            
            # 权限检查（复用父代理的钩子）
            blocked = trigger_hooks("PreToolUse", block)
            if blocked:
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
                    print(f"  \033[90m[sub] {block.name}: {str(output)[:100]}\033[0m")
                except Exception as e:
                    output = f"Error: {e}"
                    print(f"  \033[31m[sub] {block.name} failed: {e}\033[0m")
            else:
                output = f"Unknown tool: {block.name}"
                print(f"  \033[31m[sub] Unknown tool: {block.name}\033[0m")
            
            results.append({
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": output
            })
        
        # 添加工具结果
        if results:
            messages.append({"role": "user", "content": results})
    
    # 提取最终结果
    result = extract_text(messages[-1]["content"])
    
    # 如果最后一条消息没有文本，向前查找
    if not result:
        for msg in reversed(messages):
            if msg["role"] == "assistant":
                result = extract_text(msg["content"])
                if result:
                    break
    
    # 最终回退
    if not result:
        result = "Subagent completed but no text response."
    
    print(f"\033[35m[Subagent done]\033[0m")
    return result


# 添加 task 工具到父代理
PARENT_TOOLS.append({
    "name": "task",
    "description": "Launch a subagent to handle a complex subtask. Returns only the final conclusion. "
                   "Use this for tasks that require isolated context or can be done independently.",
    "input_schema": {
        "type": "object",
        "properties": {"description": {"type": "string"}},
        "required": ["description"]
    }
})

# 注册 task 工具处理器
TOOL_HANDLERS["task"] = spawn_subagent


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


# 权限钩子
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
    print(f"\033[90m[HOOK] {block.name}\033[0m")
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
#  agent_loop — with nag reminder and task dispatch
# ═══════════════════════════════════════════════════════════

rounds_since_todo = 0

def agent_loop(messages: list, max_iterations: int = 15):
    """
    父 Agent 循环，支持任务规划和子代理委派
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
                    "content": "<reminder>Please update your todo list with the current progress.</reminder>"
                })
                rounds_since_todo = 0
            
            # 调用模型
            response = client.messages.create(
                model=MODEL,
                system=SYSTEM,
                messages=messages,
                tools=PARENT_TOOLS,
                max_tokens=8000,
            )
            
            # 添加助手消息
            messages.append({"role": "assistant", "content": response.content})
            
            # 如果没有工具调用，结束
            if response.stop_reason != "tool_use":
                trigger_hooks("Stop", messages)
                return
            
            # 处理工具调用
            rounds_since_todo += 1
            results = []
            
            for block in response.content:
                if block.type != "tool_use":
                    continue
                
                print(f"\n\033[36m🔧 Tool Call: {block.name}\033[0m")
                
                # 权限检查
                blocked = trigger_hooks("PreToolUse", block)
                if blocked:
                    print(f"\033[31m⛔ Blocked: {blocked}\033[0m")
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
                        
                        # 重置计数器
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
            
            # 添加工具结果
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
    print("s06: Subagent with Ollama + Anthropic API")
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