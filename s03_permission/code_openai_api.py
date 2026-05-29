#!/usr/bin/env python3
"""
s03_permission_ollama_openai.py - Permission System with Ollama + OpenAI SDK

三层权限检查系统，基于 Ollama 本地模型和 OpenAI SDK。

Three gates inserted before tool execution:

    Gate 1: Hard deny list (rm -rf /, sudo, ...)
    Gate 2: Rule matching (write outside workspace? destructive cmd?)
    Gate 3: User approval (pause and wait for confirmation)

Usage:
    pip install openai python-dotenv
    ollama pull qwen3.6
    python s03_permission_ollama_openai.py

    # Optional: .env with OPENAI_BASE_URL=http://localhost:11434/v1
"""

import json
import os
import subprocess
from pathlib import Path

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

SYSTEM = f"You are a coding agent at {WORKDIR}. All destructive operations require user approval. Use tools to solve tasks. Act, don't explain."


# ═══════════════════════════════════════════════════════════
#  FROM s02: Tool Implementations (unchanged)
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
#  FROM s02: Tool Definitions & Dispatch (OpenAI format)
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
#  NEW in s03: Three-Gate Permission Pipeline
# ═══════════════════════════════════════════════════════════

# Gate 1: Hard deny list — always forbidden
DENY_LIST = [
    "rm -rf /", "rm -rf /*", "sudo", "shutdown", "reboot", 
    "mkfs", "dd if=", "> /dev/sda", ":(){ :|:& };:",  # fork bomb
    "chmod 777 /", "chown -R", "kill -9", "pkill"
]

def check_deny_list(command: str) -> str | None:
    """Gate 1: 检查是否在黑名单中"""
    for pattern in DENY_LIST:
        if pattern in command:
            return f"Blocked: '{pattern}' is on the deny list"
    return None


# Gate 2: Rule matching — context-dependent checks
PERMISSION_RULES = [
    {
        "tools": ["write_file", "edit_file"],
        "check": lambda args: not (WORKDIR / args.get("path", "")).resolve().is_relative_to(WORKDIR),
        "message": "Writing outside workspace"
    },
    {
        "tools": ["bash"],
        "check": lambda args: any(kw in args.get("command", "") for kw in ["rm ", "rm -rf", "> /etc/", "chmod 777", "mv ", "dd if="]),
        "message": "Potentially destructive command"
    },
    {
        "tools": ["bash"],
        "check": lambda args: any(kw in args.get("command", "") for kw in ["curl", "wget", "pip install", "npm install"]),
        "message": "Downloading or installing packages"
    },
    {
        "tools": ["write_file", "edit_file"],
        "check": lambda args: args.get("path", "").endswith((".pyc", ".exe", ".bin", ".so")),
        "message": "Writing binary or compiled file"
    },
]

def check_rules(tool_name: str, args: dict) -> str | None:
    """Gate 2: 检查是否匹配任何规则"""
    for rule in PERMISSION_RULES:
        if tool_name in rule["tools"] and rule["check"](args):
            return rule["message"]
    return None


# Gate 3: User approval — wait for confirmation after rule match
def ask_user(tool_name: str, args: dict, reason: str) -> str:
    """Gate 3: 询问用户是否允许执行"""
    print(f"\n\033[33m⚠  PERMISSION CHECK: {reason}\033[0m")
    print(f"   Tool: {tool_name}")
    print(f"   Arguments: {args}")
    
    # 显示更多上下文信息
    if tool_name == "bash" and "command" in args:
        print(f"   Command: {args['command'][:200]}")
    elif tool_name in ["write_file", "edit_file"] and "path" in args:
        print(f"   Target: {args['path']}")
    
    choice = input("   Allow this operation? [y/N] ").strip().lower()
    return "allow" if choice in ("y", "yes") else "deny"


# Pipeline: all three gates chained
def check_permission(tool_name: str, arguments: dict) -> tuple[bool, str]:
    """
    三层权限检查管道
    
    返回:
        (True, ""): 权限通过
        (False, reason): 权限被拒绝，返回原因
    """
    # Gate 1: 硬拒绝列表（仅对 bash 检查，因为最危险）
    if tool_name == "bash":
        command = arguments.get("command", "")
        reason = check_deny_list(command)
        if reason:
            print(f"\n\033[31m⛔ PERMISSION DENIED (Gate 1 - Deny List)\033[0m")
            print(f"   {reason}")
            return False, reason
    
    # Gate 2: 规则匹配（所有工具）
    reason = check_rules(tool_name, arguments)
    if reason:
        # Gate 3: 用户确认
        decision = ask_user(tool_name, arguments, reason)
        if decision == "deny":
            print(f"\033[31m⛔ PERMISSION DENIED (Gate 3 - User Rejection)\033[0m")
            return False, reason
        else:
            print(f"\033[32m✓ PERMISSION GRANTED (User Approved)\033[0m")
    
    return True, ""


# ═══════════════════════════════════════════════════════════
#  agent_loop — OpenAI SDK version with permission system
# ═══════════════════════════════════════════════════════════

def agent_loop(messages: list, max_iterations: int = 10):
    """
    Agent 循环，集成权限检查系统（严格修复版）
    
    关键修复：权限拒绝后立即中断工具处理循环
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
            
            # 如果没有工具调用，结束循环
            if not choice.message.tool_calls:
                return
            
            results = []
            permission_denied = False
            
            # ⭐ 关键修复：使用 break 而不是 continue
            for idx, tool_call in enumerate(choice.message.tool_calls):
                tool_name = tool_call.function.name
                arguments = json.loads(tool_call.function.arguments)
                
                # ⭐ 如果已经拒绝，立即中断整个循环
                if permission_denied:
                    print(f"\n\033[31m⛔ 权限已拒绝，终止处理剩余 {len(choice.message.tool_calls) - idx} 个工具\033[0m")
                    break  # ⭐ 使用 break 完全退出循环
                
                print(f"\n\033[36m🔧 Tool Call {idx + 1}: {tool_name}\033[0m")
                print(f"   Arguments: {json.dumps(arguments, ensure_ascii=False)[:200]}")
                
                # 权限检查
                permitted, reason = check_permission(tool_name, arguments)
                
                if not permitted:
                    permission_denied = True
                    results.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": f"PERMISSION DENIED: {reason}. Task stopped."
                    })
                    print(f"\n\033[31m⛔ 权限被拒绝，停止处理所有工具\033[0m")
                    break  # ⭐ 立即退出循环
                
                # 权限通过，执行工具
                print(f"\033[36m✓ 权限检查通过，执行工具...\033[0m")
                handler = TOOL_HANDLERS.get(tool_name)
                
                if handler:
                    try:
                        output = handler(**arguments)
                        print(f"\033[32m✓ Tool executed successfully\033[0m")
                        output_preview = str(output)[:300]
                        if output_preview:
                            print(f"   Output: {output_preview}{'...' if len(str(output)) > 300 else ''}")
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
            messages.extend(results)
            
            # ⭐ 如果有权限被拒绝，不继续循环
            if permission_denied:
                print(f"\n\033[33m⚠ 由于权限拒绝，停止本轮执行\033[0m")
                break
                
    except Exception as e:
        print(f"\033[31m错误: {e}\033[0m")
        messages.append({"role": "assistant", "content": f"执行出错: {e}"})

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
    print("s03: Permission System with Ollama + OpenAI SDK")
    print(f"API URL: {base_url}")
    print(f"Model: {MODEL}")
    print(f"Working Directory: {WORKDIR}")
    print("=" * 70)
    print("\n权限系统已启用 - 三层安全检查:")
    print("  🚫 Gate 1: Hard deny list (always blocked)")
    print("  ⚠️  Gate 2: Rule matching (requires approval)")
    print("  👤 Gate 3: User approval (you decide)")
    print("\n可用工具:")
    print("  • bash        - 执行 shell 命令")
    print("  • read_file   - 读取文件")
    print("  • write_file  - 写入文件")
    print("  • edit_file   - 编辑文件")
    print("  • glob        - 搜索文件")
    print("\n输入问题，回车发送。输入 q 退出。\n")

    history = []
    
    while True:
        try:
            query = input("\033[36ms03 >> \033[0m")
        except (EOFError, KeyboardInterrupt):
            print("\n再见！")
            break
            
        if query.strip().lower() in ("q", "exit", ""):
            break
            
        # 添加用户消息
        history.append({"role": "user", "content": query})
        
        # 运行 agent 循环
        agent_loop(history)
        
        # 提取并显示最终响应
        final_response = extract_final_response(history)
        if final_response:
            print(f"\n\033[32m🤖 Assistant:\033[0m {final_response}")
        else:
            # 如果没找到文本响应，尝试显示最后一条助手消息
            for msg in reversed(history):
                if msg["role"] == "assistant" and isinstance(msg.get("content"), str):
                    print(f"\n\033[32m🤖 Assistant:\033[0m {msg['content']}")
                    break
        
        print()  # 空行分隔