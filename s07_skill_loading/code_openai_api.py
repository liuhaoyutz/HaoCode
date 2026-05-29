#!/usr/bin/env python3
"""
s07_skill_loading_ollama_openai.py - Skill Loading with Ollama + OpenAI SDK

两层知识注入系统：
  Layer 1 (cheap, always present): SYSTEM prompt includes skill names + one-line descriptions
  Layer 2 (expensive, on demand): Agent calls load_skill("name") → full SKILL.md content

Skills directory structure:
  skills/
    agent-builder/SKILL.md
    code-review/SKILL.md
    mcp-builder/SKILL.md
    pdf/SKILL.md

Usage:
    pip install openai python-dotenv
    ollama pull qwen3.6
    python s07_skill_loading_ollama_openai.py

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
base_url = os.getenv("OPENAI_BASE_URL") or "http://localhost:11434/v1"
client = OpenAI(base_url=base_url, api_key=os.getenv("OPENAI_API_KEY") or "ollama")
MODEL = os.getenv("MODEL_ID", "qwen3.6")
WORKDIR = Path.cwd()
SKILLS_DIR = WORKDIR / "skills"
TASKS_DIR = WORKDIR / ".tasks"
TASKS_DIR.mkdir(exist_ok=True)

# 子代理系统提示
SUB_SYSTEM = (
    f"You are a coding agent at {WORKDIR}. "
    "Complete the task you were given, then return a concise summary. "
    "Do not delegate further. Use available tools to accomplish the task."
)
# ===================================================


# ═══════════════════════════════════════════════════════════
#  Skill Loading System
# ═══════════════════════════════════════════════════════════

def _parse_frontmatter(text: str) -> tuple[dict, str]:
    """Parse YAML frontmatter from SKILL.md. Returns (meta, body)."""
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    meta = {}
    for line in parts[1].strip().splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta, parts[2].strip()


# Build skill registry at startup
SKILL_REGISTRY: dict[str, dict] = {}

def _scan_skills():
    """Scan skills/ dir, populate SKILL_REGISTRY with name/description/content."""
    if not SKILLS_DIR.exists():
        return
    for d in sorted(SKILLS_DIR.iterdir()):
        if not d.is_dir():
            continue
        manifest = d / "SKILL.md"
        if manifest.exists():
            raw = manifest.read_text()
            meta, body = _parse_frontmatter(raw)
            name = meta.get("name", d.name)
            desc = meta.get("description", raw.split("\n")[0].lstrip("#").strip())
            SKILL_REGISTRY[name] = {"name": name, "description": desc, "content": raw}

_scan_skills()

def list_skills() -> str:
    """List all skills (name + one-line description)."""
    if not SKILL_REGISTRY:
        return "(no skills found)"
    return "\n".join(f"- **{s['name']}**: {s['description']}" for s in SKILL_REGISTRY.values())

def load_skill(name: str) -> str:
    """Load full skill content. Lookup via registry — no path traversal."""
    skill = SKILL_REGISTRY.get(name)
    if not skill:
        return f"Skill not found: {name}"
    return skill["content"]


# ═══════════════════════════════════════════════════════════
#  Build System Prompt with Skill Catalog
# ═══════════════════════════════════════════════════════════

def build_system() -> str:
    """Build SYSTEM prompt with skill catalog and tool guidance."""
    catalog = list_skills()
    return f"""You are a coding agent at {WORKDIR}.

## 🔧 Task Planning (MANDATORY)
For ANY task requiring multiple steps, you MUST:
1. Call todo_write FIRST to create a plan
2. Update status as you complete each step
3. Use status: pending → in_progress → completed

## 🚀 Complex Task Delegation
For complex sub-problems that can be solved independently:
- Use the task tool to spawn a subagent
- Subagents work with fresh context and return only final results
- Example: task(description="Analyze file X for security issues")

## 📚 Available Skills
{catalog}

When you need detailed guidance:
- Use load_skill("skill-name") to get full documentation
- Load skills only when needed (they don't auto-load)
- Skills contain best practices, guidelines, and step-by-step instructions

## 🛠️ Other Tools
- bash: Execute shell commands
- read_file: Read file contents
- write_file: Write content to files
- edit_file: Edit file contents (replace text)
- glob: Find files by pattern

## Rules
- Plan before executing multi-step tasks
- Delegate complex independent sub-problems
- Load skills when you need expert guidance
- Return concise results
- Act, don't explain unless necessary"""

SYSTEM = build_system()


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
#  Subagent Implementation
# ═══════════════════════════════════════════════════════════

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

def spawn_subagent(description: str) -> str:
    """生成子代理，使用全新的上下文执行任务"""
    print(f"\n\033[35m[Subagent spawned]\033[0m")
    print(f"\033[90mTask: {description[:200]}\033[0m")
    
    messages = [
        {"role": "system", "content": SUB_SYSTEM},
        {"role": "user", "content": description}
    ]
    
    for turn in range(30):
        try:
            response = client.chat.completions.create(
                model=MODEL,
                messages=messages,
                tools=SUBAGENT_TOOLS,
                tool_choice="auto",
                max_tokens=4000,
                temperature=0.7,
            )
        except Exception as e:
            print(f"\033[31m[Subagent] API Error: {e}\033[0m")
            return f"Subagent failed: {e}"
        
        choice = response.choices[0]
        messages.append(choice.message.model_dump(mode="json"))
        
        if not choice.message.tool_calls:
            break
        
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
        
        if results:
            messages.extend(results)
    
    # 提取最终结果
    result = extract_text(messages[-1].get("content", ""))
    if not result:
        for msg in reversed(messages):
            if msg["role"] == "assistant":
                result = extract_text(msg.get("content", ""))
                if result:
                    break
        if not result:
            result = "Subagent stopped after 30 turns without final answer."
    
    print(f"\033[35m[Subagent done]\033[0m")
    return result


# ═══════════════════════════════════════════════════════════
#  Tool Definitions (OpenAI format)
# ═══════════════════════════════════════════════════════════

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
    },
    {
        "type": "function",
        "function": {
            "name": "task",
            "description": "Launch a subagent to handle a complex subtask. Returns only the final conclusion.",
            "parameters": {
                "type": "object",
                "properties": {"description": {"type": "string"}},
                "required": ["description"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "load_skill",
            "description": "Load the full content of a skill by name. Skills contain expert knowledge, best practices, and guidelines.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"]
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
    "task": spawn_subagent,
    "load_skill": load_skill,
}


# ═══════════════════════════════════════════════════════════
#  Hook System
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
    for pattern in DENY_LIST:
        if tool_name == "bash" and pattern in arguments.get("command", ""):
            print(f"\n\033[31m⛔ Blocked: '{pattern}'\033[0m")
            return "Permission denied"
    return None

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

register_hook("UserPromptSubmit", context_inject_hook)
register_hook("PreToolUse", permission_hook)
register_hook("PreToolUse", log_hook)
register_hook("Stop", summary_hook)


# ═══════════════════════════════════════════════════════════
#  agent_loop
# ═══════════════════════════════════════════════════════════

rounds_since_todo = 0

def agent_loop(messages: list, max_iterations: int = 15):
    global rounds_since_todo
    iterations = 0
    
    try:
        while iterations < max_iterations:
            iterations += 1
            
            # nag reminder
            if rounds_since_todo >= 3 and messages:
                print(f"\n\033[33m⚠ [NAG] 已 {rounds_since_todo} 轮未更新任务列表\033[0m")
                messages.append({
                    "role": "user",
                    "content": "<reminder>Please update your todo list with the current progress. Use todo_write tool to mark completed tasks and update in_progress tasks.</reminder>"
                })
                rounds_since_todo = 0
            
            # 构建消息
            full_messages = [
                {"role": "system", "content": SYSTEM},
            ] + messages
            
            response = client.chat.completions.create(
                model=MODEL,
                messages=full_messages,
                tools=BASE_TOOLS,
                tool_choice="auto",
                max_tokens=4000,
                temperature=0.7,
            )
            
            choice = response.choices[0]
            messages.append(choice.message.model_dump(mode="json"))
            
            if not choice.message.tool_calls:
                trigger_hooks("Stop", messages)
                return
            
            rounds_since_todo += 1
            results = []
            permission_denied = False
            
            for idx, tool_call in enumerate(choice.message.tool_calls):
                tool_name = tool_call.function.name
                arguments = json.loads(tool_call.function.arguments)
                
                if permission_denied:
                    print(f"\n\033[33m⚠ SKIPPING {tool_name}\033[0m")
                    results.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": "Skipped: Previous tool was denied."
                    })
                    continue
                
                print(f"\n\033[36m🔧 Tool Call {idx + 1}: {tool_name}\033[0m")
                print(f"   Arguments: {json.dumps(arguments, ensure_ascii=False)[:200]}")
                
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
                
                handler = TOOL_HANDLERS.get(tool_name)
                if handler:
                    try:
                        output = handler(**arguments)
                        print(f"\033[32m✓ Tool executed successfully\033[0m")
                        output_preview = str(output)[:300]
                        if output_preview:
                            print(f"   Output: {output_preview}{'...' if len(str(output)) > 300 else ''}")
                        
                        if tool_name == "todo_write":
                            rounds_since_todo = 0
                            print(f"\033[90m[NAG] Counter reset after todo_write\033[0m")
                    except Exception as e:
                        output = f"Error: {e}"
                        print(f"\033[31m✗ Execution failed: {e}\033[0m")
                else:
                    output = f"Unknown tool: {tool_name}"
                    print(f"\033[31m✗ Unknown tool\033[0m")
                
                results.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": output,
                })
            
            if results:
                messages.extend(results)
            
            if permission_denied:
                print(f"\n\033[33m⚠ 权限被拒绝，停止本轮执行\033[0m")
                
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
    print("s07: Skill Loading with Ollama + OpenAI SDK")
    print(f"API URL: {base_url}")
    print(f"Model: {MODEL}")
    print(f"Working Directory: {WORKDIR}")
    print(f"Skills Directory: {SKILLS_DIR}")
    print("=" * 70)
    print("\n技能加载系统:")
    print("  📚 Layer 1: Skill catalog in SYSTEM prompt (lightweight)")
    print("  📖 Layer 2: load_skill() loads full content on demand")
    print(f"\n发现 {len(SKILL_REGISTRY)} 个技能:")
    for skill in SKILL_REGISTRY.values():
        desc_preview = skill['description'][:50] + "..." if len(skill['description']) > 50 else skill['description']
        print(f"  • {skill['name']}: {desc_preview}")
    print("\n可用工具:")
    print("  • bash, read_file, write_file, edit_file, glob")
    print("  • todo_write - 任务规划")
    print("  • task - 子代理委派")
    print("  • load_skill - 加载技能详细内容")
    print("\n输入问题，回车发送。输入 q 退出。\n")

    history = []
    
    while True:
        try:
            query = input("\033[36ms07 >> \033[0m")
        except (EOFError, KeyboardInterrupt):
            print("\n再见！")
            break
            
        if query.strip().lower() in ("q", "exit", ""):
            break
        
        trigger_hooks("UserPromptSubmit", query)
        history.append({"role": "user", "content": query})
        agent_loop(history)
        
        final_response = extract_final_response(history)
        if final_response:
            print(f"\n\033[32m🤖 Assistant:\033[0m {final_response}")
        print()