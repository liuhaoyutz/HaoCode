#!/usr/bin/env python3
"""
s04_hooks_ollama.py - Hook System with Ollama + Anthropic API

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
                     │   Yes ──▶ tool_use block ──┐ │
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
    pip install anthropic python-dotenv httpx
    ollama pull qwen3.6
    python s04_hooks_ollama.py

    # Optional: .env with ANTHROPIC_BASE_URL=http://localhost:11434
"""

import os
import subprocess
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
# ===================================================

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
#  FROM s02: Tool Definitions & Dispatch (Anthropic format)
# ═══════════════════════════════════════════════════════════

TOOLS = [
    {"name": "bash", "description": "Run a shell command.",
     "input_schema": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}},
    {"name": "read_file", "description": "Read file contents.",
     "input_schema": {"type": "object", "properties": {"path": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["path"]}},
    {"name": "write_file", "description": "Write content to a file.",
     "input_schema": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}},
    {"name": "edit_file", "description": "Replace exact text in a file once.",
     "input_schema": {"type": "object", "properties": {"path": {"type": "string"}, "old_text": {"type": "string"}, "new_text": {"type": "string"}}, "required": ["path", "old_text", "new_text"]}},
    {"name": "glob", "description": "Find files matching a glob pattern.",
     "input_schema": {"type": "object", "properties": {"pattern": {"type": "string"}}, "required": ["pattern"]}},
]

TOOL_HANDLERS = {
    "bash": run_bash, "read_file": run_read, "write_file": run_write,
    "edit_file": run_edit, "glob": run_glob,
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

def permission_hook(block):
    """
    PreToolUse: 权限检查钩子
    检查工具调用是否被允许，如果不允许返回错误信息
    """
    # Gate 1: 硬拒绝列表（仅 bash）
    if block.name == "bash":
        command = block.input.get("command", "")
        for pattern in DENY_LIST:
            if pattern in command:
                print(f"\n\033[31m⛔ PERMISSION DENIED (Deny List)\033[0m")
                print(f"   Blocked: '{pattern}' is forbidden")
                return f"Permission denied: {pattern} is on deny list"
        
        # Gate 2: 危险命令检测
        for kw in DESTRUCTIVE:
            if kw in command:
                print(f"\n\033[33m⚠  Potentially destructive command\033[0m")
                print(f"   Tool: {block.name}({block.input})")
                choice = input("   Allow this operation? [y/N] ").strip().lower()
                if choice not in ("y", "yes"):
                    return "Permission denied by user"
    
    # Gate 3: 工作目录外写操作检测
    if block.name in ("write_file", "edit_file"):
        path = block.input.get("path", "")
        try:
            if not (WORKDIR / path).resolve().is_relative_to(WORKDIR):
                print(f"\n\033[33m⚠  Writing outside workspace\033[0m")
                print(f"   Tool: {block.name}({block.input})")
                choice = input("   Allow this operation? [y/N] ").strip().lower()
                if choice not in ("y", "yes"):
                    return "Permission denied: writing outside workspace"
        except Exception:
            return f"Permission denied: invalid path '{path}'"
    
    return None  # 权限通过


def log_hook(block):
    """PreToolUse: 记录所有工具调用"""
    args_preview = str(list(block.input.values()))[:80]
    print(f"\033[90m[HOOK] PreToolUse: {block.name}({args_preview})\033[0m")
    return None


def rate_limit_hook(block):
    """PreToolUse: 速率限制示例（可选）"""
    # 这里可以实现速率限制逻辑
    # 例如：检查最近1分钟内的工具调用次数
    return None  # None 表示允许执行


# ---------- PostToolUse Hooks ----------
def large_output_hook(block, output):
    """PostToolUse: 检查输出是否过大"""
    output_str = str(output)
    if len(output_str) > 100000:
        print(f"\033[33m[HOOK] ⚠ Large output from {block.name}: {len(output_str)} chars\033[0m")
    elif len(output_str) > 10000:
        print(f"\033[90m[HOOK] Large output from {block.name}: {len(output_str)} chars\033[0m")
    return None


def performance_hook(block, output):
    """PostToolUse: 性能监控示例"""
    if hasattr(block, '_start_time'):
        duration = datetime.now() - block._start_time
        if duration.total_seconds() > 5:
            print(f"\033[33m[HOOK] ⚠ Slow operation: {block.name} took {duration.total_seconds():.2f}s\033[0m")
    return None


# ---------- Stop Hooks ----------
def summary_hook(messages: list):
    """Stop: 打印会话统计信息"""
    # 统计工具调用次数
    tool_count = 0
    for m in messages:
        content = m.get("content")
        if isinstance(content, list):
            for b in content:
                if hasattr(b, 'type') and b.type == "tool_result":
                    tool_count += 1
                elif isinstance(b, dict) and b.get("type") == "tool_result":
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
#  agent_loop — same structure as s03, but no hard-coded check
#  s03: if not check_permission(block): ...
#  s04: if trigger_hooks("PreToolUse", block): ...
# ═══════════════════════════════════════════════════════════

def agent_loop(messages: list, max_iterations: int = 10):
    """
    Agent 循环，集成钩子系统
    
    与 s03 的主要区别：
    1. 权限检查通过 PreToolUse hook 实现
    2. 日志记录通过 PreToolUse hook 实现
    3. 输出处理通过 PostToolUse hook 实现
    4. 统计报告通过 Stop hook 实现
    """
    iterations = 0
    
    try:
        while iterations < max_iterations:
            iterations += 1
            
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
            results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                
                print(f"\n\033[36m🔧 Tool Call: {block.name}\033[0m")
                
                # ⭐ s04 核心改动：通过钩子检查权限（替代硬编码的 check_permission）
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
                        # 记录开始时间（用于性能监控）
                        if hasattr(block, '__dict__'):
                            block._start_time = datetime.now()
                        
                        output = handler(**block.input)
                        print(f"\033[32m✓ Tool executed successfully\033[0m")
                        output_preview = str(output)[:300]
                        if output_preview:
                            print(f"   Output: {output_preview}{'...' if len(str(output)) > 300 else ''}")
                        
                        # ⭐ s04 核心改动：触发 PostToolUse hooks
                        trigger_hooks("PostToolUse", block, output)
                        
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
    print("s04: Hook System with Ollama + Anthropic API")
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