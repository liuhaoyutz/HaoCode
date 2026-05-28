#!/usr/bin/env python3
"""
s03_permission_ollama.py - Permission System with Ollama + Anthropic API

三层权限检查系统，基于 Ollama 本地模型和 Anthropic SDK。

Three gates inserted before tool execution:

    Gate 1: Hard deny list (rm -rf /, sudo, ...)
    Gate 2: Rule matching (write outside workspace? destructive cmd?)
    Gate 3: User approval (pause and wait for confirmation)

Usage:
    pip install anthropic python-dotenv httpx
    ollama pull qwen3.6
    python s03_permission_ollama.py

    # Optional: .env with ANTHROPIC_BASE_URL=http://localhost:11434
"""

import os
import subprocess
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
# Anthropic接口的base_url不能带/v1，Anthropic SDK会自动补上/v1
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
def check_permission(block) -> bool:
    """
    三层权限检查管道
    
    返回:
        True: 权限通过，可以执行
        False: 权限被拒绝，不应执行
    """
    # Gate 1: 硬拒绝列表（仅对 bash 检查，因为最危险）
    if block.name == "bash":
        command = block.input.get("command", "")
        reason = check_deny_list(command)
        if reason:
            print(f"\n\033[31m⛔ PERMISSION DENIED (Gate 1 - Deny List)\033[0m")
            print(f"   {reason}")
            return False
    
    # Gate 2: 规则匹配（所有工具）
    reason = check_rules(block.name, block.input)
    if reason:
        # Gate 3: 用户确认
        decision = ask_user(block.name, block.input, reason)
        if decision == "deny":
            print(f"\033[31m⛔ PERMISSION DENIED (Gate 3 - User Rejection)\033[0m")
            return False
        else:
            print(f"\033[32m✓ PERMISSION GRANTED (User Approved)\033[0m")
    
    return True


# ═══════════════════════════════════════════════════════════
#  agent_loop — same as s02, with check_permission() inserted
# ═══════════════════════════════════════════════════════════

def agent_loop(messages: list, max_iterations: int = 10):
    """
    Agent 循环，集成权限检查系统
    
    与 s02 的主要区别：
    1. 执行工具前调用 check_permission()
    2. 权限被拒绝时返回错误信息给模型
    3. 添加最大迭代次数防止无限循环
    4. ⭐ 权限拒绝后停止执行后续所有工具
    """
    iterations = 0
    
    try:
        while iterations < max_iterations:
            iterations += 1
            
            response = client.messages.create(
                model=MODEL, 
                system=SYSTEM, 
                messages=messages,
                tools=TOOLS, 
                max_tokens=8000,
            )
            
            messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason != "tool_use":
                return

            results = []
            permission_denied = False  # ⭐ 添加权限拒绝标志
            
            for block in response.content:
                if block.type != "tool_use":
                    continue

                print(f"\n\033[36m🔧 Tool Call: {block.name}\033[0m")
                
                # ⭐ 如果之前有工具被拒绝，跳过后续所有工具
                if permission_denied:
                    print(f"\033[33m⚠ Skipping {block.name} due to previous permission denial\033[0m")
                    results.append({
                        "type": "tool_result", 
                        "tool_use_id": block.id,
                        "content": "Skipped: Previous tool was denied by security policy."
                    })
                    continue
                
                # ⭐ s03 核心改动：执行前通过权限管道检查
                if not check_permission(block):
                    # 权限被拒绝，设置标志
                    permission_denied = True
                    # 权限被拒绝，返回错误信息给模型
                    results.append({
                        "type": "tool_result", 
                        "tool_use_id": block.id,
                        "content": "Permission denied. The operation was blocked by the security system. Task aborted."
                    })
                    continue  # 跳过当前工具，但后续工具也会被跳过
                
                print(f"\n\033[36m🔧 权限检查通过\033[0m")

                # 权限通过，执行工具
                handler = TOOL_HANDLERS.get(block.name)
                if handler:
                    output = handler(**block.input)
                    print(f"\033[32m✓ Tool executed successfully\033[0m")
                    print(f"   Output: {str(output)[:200]}{'...' if len(str(output)) > 200 else ''}")
                else:
                    output = f"Unknown tool: {block.name}"
                    print(f"\033[31m✗ Unknown tool\033[0m")
                
                results.append({
                    "type": "tool_result", 
                    "tool_use_id": block.id, 
                    "content": output
                })

            messages.append({"role": "user", "content": results})
            
            # ⭐ 如果有工具被拒绝，停止当前循环，让模型看到结果后重新规划
            if permission_denied:
                print(f"\n\033[33m⚠ 权限被拒绝，停止执行后续工具\033[0m")
                # 不立即返回，让模型在下一轮看到所有被跳过的工具结果
                # 这样可以给模型完整的反馈
                
        if iterations >= max_iterations:
            print(f"\033[33m⚠ 已达到最大迭代次数 ({max_iterations})，停止执行。\033[0m")
            messages.append({
                "role": "assistant", 
                "content": f"已达到最大迭代次数 ({max_iterations})，任务可能未完成。"
            })
            
    except Exception as e:
        print(f"\033[31m错误: {e}\033[0m")
        messages.append({"role": "assistant", "content": f"执行出错: {e}"})


def extract_final_response(messages: list) -> str:
    """从对话历史中提取最终的文本响应"""
    for msg in reversed(messages):
        if msg["role"] == "assistant":
            content = msg.get("content")
            if isinstance(content, list):
                for block in content:
                    if hasattr(block, "type") and block.type == "text":
                        return block.text
            elif isinstance(content, str):
                return content
    return ""


# ═══════════════════════════════════════════════════════════
#  Entry point
# ═══════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 70)
    print("s03: Permission System with Ollama + Anthropic API")
    print(f"API URL: {base_url}")
    print(f"Model: {MODEL}")
    print(f"Working Directory: {WORKDIR}")
    print("=" * 70)
    print("\n权限系统已启用 - 三层安全检查:")
    print("  🚫 Gate 1: Hard deny list (always blocked)")
    print("  ⚠️  Gate 2: Rule matching (requires approval)")
    print("  👤 Gate 3: User approval (you decide)")
    print("\n可用工具: bash, read_file, write_file, edit_file, glob")
    print("输入问题，回车发送。输入 q 退出。\n")

    history = []
    
    while True:
        try:
            query = input("\033[36ms03 >> \033[0m")
        except (EOFError, KeyboardInterrupt):
            print("\n再见！")
            break
            
        if query.strip().lower() in ("q", "exit", ""):
            break
            
        history.append({"role": "user", "content": query})
        agent_loop(history)
        
        final_response = extract_final_response(history)
        if final_response:
            print(f"\n\033[32m🤖 Assistant:\033[0m {final_response}")
        print()