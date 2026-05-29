#!/usr/bin/env python3
"""
s02_tool_use_ollama_openai.py - 多工具 Agent (OpenAI SDK + Ollama)

基于 OpenAI SDK 连接 Ollama 本地模型，实现多工具调用系统。
支持 bash、read_file、write_file、edit_file、glob 五个工具。

Usage:
    pip install openai python-dotenv
    ollama pull qwen3.6
    python s02_tool_use_ollama_openai.py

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
# ===============================================

SYSTEM = f"You are a coding agent at {WORKDIR}. Use tools to solve tasks. Act, don't explain."


# ═══════════════════════════════════════════════════════════
#  工具实现
# ═══════════════════════════════════════════════════════════

def safe_path(p: str) -> Path:
    """路径安全校验，防止访问工作目录外的文件"""
    path = (WORKDIR / p).resolve()
    if not path.is_relative_to(WORKDIR):
        raise ValueError(f"Path escapes workspace: {p}")
    return path


def run_bash(command: str) -> str:
    """执行 bash 命令"""
    dangerous = ["rm -rf /", "sudo", "shutdown", "reboot", "> /dev/"]
    if any(d in command for d in dangerous):
        return "Error: Dangerous command blocked"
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
#  工具定义（OpenAI Function Calling 格式）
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

# ═══════════════════════════════════════════════════════════
#  工具分发映射
# ═══════════════════════════════════════════════════════════

TOOL_HANDLERS = {
    "bash": run_bash,
    "read_file": run_read,
    "write_file": run_write,
    "edit_file": run_edit,
    "glob": run_glob,
}


# ═══════════════════════════════════════════════════════════
#  Agent 循环（OpenAI SDK 版本）
# ═══════════════════════════════════════════════════════════

def agent_loop(messages: list, max_iterations: int = 10):
    """
    Agent 循环：调用模型，执行工具，直到模型不再调用工具。
    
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
                tool_choice="auto",  # 让模型自动决定是否调用工具
                max_tokens=8000,
                temperature=0.7,
            )
            
            choice = response.choices[0]
            
            # 添加助手消息到历史
            messages.append(choice.message.model_dump(mode="json"))
            
            # 如果没有工具调用，结束循环
            if not choice.message.tool_calls:
                return
            
            # 执行所有工具调用
            for tool_call in choice.message.tool_calls:
                # 解析工具名称和参数
                tool_name = tool_call.function.name
                arguments = json.loads(tool_call.function.arguments)
                
                print(f"\033[33m> {tool_name}\033[0m")
                print(f"  参数: {json.dumps(arguments, ensure_ascii=False)[:100]}")
                
                # 获取并执行对应的工具
                handler = TOOL_HANDLERS.get(tool_name)
                if handler:
                    output = handler(**arguments)
                else:
                    output = f"Unknown tool: {tool_name}"
                
                # 显示输出摘要
                output_preview = str(output)[:300]
                print(f"  输出: {output_preview}{'...' if len(str(output)) > 300 else ''}")
                
                # 添加工具结果到历史（OpenAI 格式）
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": output,
                })
            
            # 循环继续，模型会看到工具结果
            print()  # 空行分隔
            
        if iterations >= max_iterations:
            print(f"\033[33m已达到最大迭代次数 ({max_iterations})，停止执行。\033[0m")
            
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
            elif content and isinstance(content, list):
                # 处理可能的 content 数组格式
                for block in content:
                    if isinstance(block, dict) and block.get("type") == "text":
                        return block.get("text", "")
    return ""


# ═══════════════════════════════════════════════════════════
#  主程序入口
# ═══════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 70)
    print("s02: 多工具 Agent (OpenAI SDK + Ollama)")
    print(f"API URL: {base_url}")
    print(f"Model: {MODEL}")
    print(f"工作目录: {WORKDIR}")
    print("=" * 70)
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
            query = input("\033[36ms02 >> \033[0m")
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
            print(f"\n\033[32m助手:\033[0m {final_response}")
        else:
            # 如果没找到文本响应，尝试显示最后一条助手消息
            for msg in reversed(history):
                if msg["role"] == "assistant":
                    if isinstance(msg.get("content"), str):
                        print(f"\n\033[32m助手:\033[0m {msg['content']}")
                    break
        
        print()  # 空行分隔