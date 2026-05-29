#!/usr/bin/env python3
"""
s04_hooks_ollama_openai.py - Hook System with Ollama + OpenAI SDK

将横切关注点（权限检查、日志、统计）从主循环中抽离到钩子系统。

Hook System Architecture:
  User types query
       │
       ▼
  ┌──────────────────┐
  │ UserPromptSubmit │ ── trigger_hooks() before LLM
  └────────┬─────────┘
           ▼
  ┌────────────┐     ┌─────────────────────────────┐
  │  messages  │────▶│  LLM (stop_reason=tool_use?)│
  └────────────┘     │   No ──▶ Stop hooks ──▶ exit │
                     │   Yes ──▶ tool_calls ──────┐ │
                     └────────────────────────────┘ │
                                                    ▼
                                          ┌──────────────────┐
                                          │ trigger_hooks()   │
                                          │  PreToolUse:      │
                                          │   permission_hook │
                                          │   log_hook        │
                                          └───────┬──────────┘
                                                  │ (not blocked)
                                          ┌───────▼──────────┐
                                          │ TOOL_HANDLERS[x]  │
                                          └───────┬──────────┘
                                                  │
                                          ┌───────▼──────────┐
                                          │ trigger_hooks()   │
                                          │  PostToolUse:     │
                                          │   large_output    │
                                          └───────┬──────────┘
                                                  │
                                          results ──▶ back to messages

Usage:
    pip install openai python-dotenv
    ollama pull qwen3.6
    python s04_hooks_ollama_openai.py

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
# OpenAI接口的base_url必须带"v1"，SDK不会自动补上"v1"，没有会出错
base_url = os.getenv("OPENAI_BASE_URL") or "http://localhost:11434/v1"
client = OpenAI(base_url=base_url, api_key=os.getenv("OPENAI_API_KEY") or "ollama")
MODEL = os.getenv("MODEL_ID", "qwen3.6")
WORKDIR = Path.cwd()
# =================================================

SYSTEM = f"You are a coding agent at {WORKDIR}. Use tools to solve tasks. Act, don't explain."


# ═══════════════════════════════════════════════════════════
#  FROM s02-s03: Tool Implementations (unchanged)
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
#  FROM s02: Tool Definitions (OpenAI format)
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
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read file contents.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path"},
                    "limit": {"type": "integer", "description": "Max lines to read"}
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Write content to a file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path"},
                    "content": {"type": "string", "description": "Content to write"}
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "Replace exact text in a file once.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path"},
                    "old_text": {"type": "string", "description": "Text to replace"},
                    "new_text": {"type": "string", "description": "Replacement text"}
                },
                "required": ["path", "old_text", "new_text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "glob",
            "description": "Find files matching a glob pattern.",
            "parameters": {
                "type": "object",
                "properties": {"pattern": {"type": "string", "description": "Glob pattern"}},
                "required": ["pattern"],
            },
        },
    },
]

TOOL_HANDLERS = {
    "bash": run_bash,
    "read_file": run_read,
    "write_file": run_write,
    "edit_file": run_edit,
    "glob": run_glob,
}


# ═══════════════════════════════════════════════════════════
#  NEW in s04: Hook System
# ═══════════════════════════════════════════════════════════

# Hook 注册表
HOOKS = {
    "UserPromptSubmit": [],  # 用户输入后，LLM 调用前
    "PreToolUse": [],        # 工具执行前
    "PostToolUse": [],       # 工具执行后
    "Stop": []               # Agent 循环结束时
}

def register_hook(event: str, callback):
    """注册一个钩子函数"""
    if event in HOOKS:
        HOOKS[event].append(callback)
    else:
        raise ValueError(f"Unknown event: {event}")

def trigger_hooks(event: str, *args):
    """
    触发指定事件的所有钩子
    
    返回:
        - 对于 PreToolUse: 第一个非 None 的返回值（用于阻止工具执行）
        - 对于其他事件: None
    """
    for callback in HOOKS[event]:
        result = callback(*args)
        if result is not None and event == "PreToolUse":
            return result  # 短路：第一个阻止结果返回
    return None


# ═══════════════════════════════════════════════════════════
#  Hook Implementations
# ═══════════════════════════════════════════════════════════

# ---------- UserPromptSubmit Hooks ----------
def context_inject_hook(query: str):
    """在用户输入时注入上下文信息"""
    print(f"\033[90m[HOOK] UserPromptSubmit: working in {WORKDIR}\033[0m")
    print(f"\033[90m[HOOK] Query: {query[:100]}{'...' if len(query) > 100 else ''}\033[0m")
    return None


# ---------- PreToolUse Hooks ----------
# 硬拒绝列表
DENY_LIST = [
    "rm -rf /", "rm -rf /*", "sudo", "shutdown", "reboot", 
    "mkfs", "dd if=", "> /dev/sda", ":(){ :|:& };:",
    "chmod 777 /", "chown -R", "kill -9"
]

# 危险命令关键词
DESTRUCTIVE = ["rm ", "rm -rf", "> /etc/", "chmod 777", "mv ", "dd if="]

def permission_hook(tool_name: str, arguments: dict):
    """
    PreToolUse: 权限检查钩子
    检查工具调用是否被允许，如果不允许返回错误信息
    """
    # Gate 1: 硬拒绝列表（仅 bash）
    if tool_name == "bash":
        command = arguments.get("command", "")
        for pattern in DENY_LIST:
            if pattern in command:
                print(f"\n\033[31m⛔ PERMISSION DENIED (Deny List)\033[0m")
                print(f"   Blocked: '{pattern}' is forbidden")
                return f"Permission denied: {pattern} is on deny list"
        
        # Gate 2: 危险命令检测
        for kw in DESTRUCTIVE:
            if kw in command:
                print(f"\n\033[33m⚠  Potentially destructive command\033[0m")
                print(f"   Tool: {tool_name}({arguments})")
                choice = input("   Allow this operation? [y/N] ").strip().lower()
                if choice not in ("y", "yes"):
                    return "Permission denied by user"
    
    # Gate 3: 工作目录外写操作检测
    if tool_name in ("write_file", "edit_file"):
        path = arguments.get("path", "")
        try:
            if not (WORKDIR / path).resolve().is_relative_to(WORKDIR):
                print(f"\n\033[33m⚠  Writing outside workspace\033[0m")
                print(f"   Tool: {tool_name}({arguments})")
                choice = input("   Allow this operation? [y/N] ").strip().lower()
                if choice not in ("y", "yes"):
                    return "Permission denied: writing outside workspace"
        except Exception:
            return f"Permission denied: invalid path '{path}'"
    
    return None  # 权限通过


def log_hook(tool_name: str, arguments: dict):
    """PreToolUse: 记录所有工具调用"""
    args_preview = str(list(arguments.values()))[:80]
    print(f"\033[90m[HOOK] PreToolUse: {tool_name}({args_preview})\033[0m")
    return None


def rate_limit_hook(tool_name: str, arguments: dict):
    """PreToolUse: 速率限制示例（可选）"""
    # 这里可以实现速率限制逻辑
    # 例如：检查最近1分钟内的工具调用次数
    return None  # None 表示允许执行


# ---------- PostToolUse Hooks ----------
def large_output_hook(tool_name: str, arguments: dict, output: str):
    """PostToolUse: 检查输出是否过大"""
    output_str = str(output)
    if len(output_str) > 100000:
        print(f"\033[33m[HOOK] ⚠ Large output from {tool_name}: {len(output_str)} chars\033[0m")
    elif len(output_str) > 10000:
        print(f"\033[90m[HOOK] Large output from {tool_name}: {len(output_str)} chars\033[0m")
    return None


def performance_hook(tool_name: str, arguments: dict, output: str):
    """PostToolUse: 性能监控示例"""
    # 注意：需要配合 PreToolUse 记录开始时间
    # 这里简化处理
    return None


# ---------- Stop Hooks ----------
def summary_hook(messages: list):
    """Stop: 打印会话统计信息"""
    # 统计工具调用次数
    tool_count = 0
    for msg in messages:
        if msg["role"] == "assistant":
            # 检查是否有 tool_calls
            if "tool_calls" in msg and msg["tool_calls"]:
                tool_count += len(msg["tool_calls"])
        elif msg["role"] == "tool":
            # OpenAI 格式的工具结果
            tool_count += 1
    
    print(f"\033[90m[HOOK] Stop: session summary\033[0m")
    print(f"\033[90m  - Total tool calls: {tool_count}\033[0m")
    print(f"\033[90m  - Total messages: {len(messages)}\033[0m")
    return None


def save_session_hook(messages: list):
    """Stop: 保存会话到文件示例"""
    # 可选：保存对话历史到文件
    # with open("session.log", "w") as f:
    #     json.dump(messages, f)
    return None


# ═══════════════════════════════════════════════════════════
#  注册所有钩子
# ═══════════════════════════════════════════════════════════

register_hook("UserPromptSubmit", context_inject_hook)

register_hook("PreToolUse", permission_hook)  # 权限检查（最重要）
register_hook("PreToolUse", log_hook)         # 日志记录
# register_hook("PreToolUse", rate_limit_hook)  # 可选：速率限制

register_hook("PostToolUse", large_output_hook)  # 输出大小检查
register_hook("PostToolUse", performance_hook)   # 性能监控

register_hook("Stop", summary_hook)           # 会话统计
# register_hook("Stop", save_session_hook)      # 可选：保存会话


# ═══════════════════════════════════════════════════════════
#  agent_loop — OpenAI SDK version with hook system
# ═══════════════════════════════════════════════════════════

class ToolCallContext:
    """工具调用上下文，用于在 hooks 之间传递数据"""
    def __init__(self, tool_name: str, arguments: dict):
        self.tool_name = tool_name
        self.arguments = arguments
        self.start_time = None
        self.metadata = {}


def agent_loop(messages: list, max_iterations: int = 10):
    """
    Agent 循环，集成钩子系统（OpenAI SDK 版本）
    
    与 Anthropic 版本的主要区别：
    1. 响应格式：response.choices[0].message
    2. 工具调用检查：choice.message.tool_calls
    3. 工具结果格式：{"role": "tool", "tool_call_id": id, "content": output}
    """
    iterations = 0
    
    try:
        while iterations < max_iterations:
            iterations += 1
            
            # 调用模型
            response = client.chat.completions.create(
                model=MODEL,
                messages=messages,
                tools=TOOLS,
                tool_choice="auto",
                max_tokens=8000,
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
                        "content": "Skipped: Previous tool was denied by security policy."
                    })
                    continue
                
                print(f"\n\033[36m🔧 Tool Call {idx + 1}: {tool_name}\033[0m")
                print(f"   Arguments: {json.dumps(arguments, ensure_ascii=False)[:200]}")
                
                # 创建工具调用上下文
                context = ToolCallContext(tool_name, arguments)
                context.start_time = datetime.now()
                
                # ⭐ s04 核心改动：通过钩子检查权限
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
                        
                        # ⭐ s04 核心改动：触发 PostToolUse hooks
                        trigger_hooks("PostToolUse", tool_name, arguments, output)
                        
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
            
            # 如果有权限被拒绝，让模型看到结果后重新规划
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
    print("s04: Hook System with Ollama + OpenAI SDK")
    print(f"API URL: {base_url}")
    print(f"Model: {MODEL}")
    print(f"Working Directory: {WORKDIR}")
    print("=" * 70)
    print("\n钩子系统已启用 - 可插拔的扩展功能:")
    print("  🔧 UserPromptSubmit: context injection")
    print("  🔧 PreToolUse: permission check, logging, rate limiting")
    print("  🔧 PostToolUse: output validation, performance monitoring")
    print("  🔧 Stop: session statistics, save session")
    print("\n可用工具: bash, read_file, write_file, edit_file, glob")
    print("输入问题，回车发送。输入 q 退出。\n")

    history = []
    
    while True:
        try:
            query = input("\033[36ms04 >> \033[0m")
        except (EOFError, KeyboardInterrupt):
            print("\n再见！")
            break
            
        if query.strip().lower() in ("q", "exit", ""):
            break
        
        # ⭐ 触发 UserPromptSubmit hooks
        trigger_hooks("UserPromptSubmit", query)
        
        # 添加用户消息并运行 agent
        history.append({"role": "user", "content": query})
        agent_loop(history)
        
        # 显示最终响应
        final_response = extract_final_response(history)
        if final_response:
            print(f"\n\033[32m🤖 Assistant:\033[0m {final_response}")
        print()