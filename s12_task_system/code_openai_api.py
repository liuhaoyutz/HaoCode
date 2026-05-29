#!/usr/bin/env python3
"""
s12_task_system_ollama_openai.py - Task System with Ollama + OpenAI SDK

任务管理系统：创建、跟踪和管理带依赖关系的任务。

Features:
  + Task dataclass with id, subject, description, status, owner, blockedBy
  + Persistent JSON storage in .tasks/ directory
  + Dependency checking (can_start)
  + Task claiming (pending → in_progress)
  + Task completion with auto-unblock downstream tasks
  + 5 new tools: create_task, list_tasks, get_task, claim_task, complete_task

Usage:
    pip install openai python-dotenv
    ollama pull qwen3.6
    python s12_task_system_ollama_openai.py

    # Optional: .env with OPENAI_BASE_URL=http://localhost:11434/v1
"""

import json
import os
import subprocess
import time
import random
import re
from pathlib import Path
from dataclasses import dataclass, asdict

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

# 目录配置
MEMORY_DIR = WORKDIR / ".memory"
MEMORY_INDEX = MEMORY_DIR / "MEMORY.md"
TRANSCRIPT_DIR = WORKDIR / ".transcripts"
TOOL_RESULTS_DIR = WORKDIR / ".task_outputs" / "tool-results"
TASKS_DIR = WORKDIR / ".tasks"

# 创建必要的目录
MEMORY_DIR.mkdir(exist_ok=True)
TASKS_DIR.mkdir(exist_ok=True)
TRANSCRIPT_DIR.mkdir(parents=True, exist_ok=True)
TOOL_RESULTS_DIR.mkdir(parents=True, exist_ok=True)


# ═══════════════════════════════════════════════════════════
#  Task System Core
# ═══════════════════════════════════════════════════════════

@dataclass
class Task:
    """任务数据类"""
    id: str
    subject: str
    description: str
    status: str          # pending | in_progress | completed
    owner: str | None    # Agent name (multi-agent scenarios)
    blockedBy: list[str] # Dependency task IDs


def _task_path(task_id: str) -> Path:
    """生成任务文件路径"""
    return TASKS_DIR / f"{task_id}.json"


def create_task(subject: str, description: str = "",
                blockedBy: list[str] | None = None) -> Task:
    """创建新任务"""
    task = Task(
        id=f"task_{int(time.time())}_{random.randint(0, 9999):04d}",
        subject=subject,
        description=description,
        status="pending",
        owner=None,
        blockedBy=blockedBy or [],
    )
    save_task(task)
    return task


def save_task(task: Task):
    """保存任务到文件"""
    _task_path(task.id).write_text(json.dumps(asdict(task), indent=2))


def load_task(task_id: str) -> Task:
    """从文件加载任务"""
    return Task(**json.loads(_task_path(task_id).read_text()))


def list_tasks() -> list[Task]:
    """列出所有任务"""
    tasks = []
    for p in sorted(TASKS_DIR.glob("task_*.json")):
        tasks.append(Task(**json.loads(p.read_text())))
    return tasks


def get_task(task_id: str) -> str:
    """获取任务详情（JSON 格式）"""
    task = load_task(task_id)
    return json.dumps(asdict(task), indent=2)


def can_start(task_id: str) -> bool:
    """检查所有依赖任务是否已完成"""
    task = load_task(task_id)
    for dep_id in task.blockedBy:
        if not _task_path(dep_id).exists():
            return False
        if load_task(dep_id).status != "completed":
            return False
    return True


def claim_task(task_id: str, owner: str = "agent") -> str:
    """认领任务"""
    task = load_task(task_id)
    if task.status != "pending":
        return f"Task {task_id} is {task.status}, cannot claim"
    
    if not can_start(task_id):
        deps = [d for d in task.blockedBy
                if not _task_path(d).exists() or load_task(d).status != "completed"]
        return f"Blocked by: {deps}"
    
    task.owner = owner
    task.status = "in_progress"
    save_task(task)
    print(f"  \033[36m[claim] {task.subject} → in_progress (owner: {owner})\033[0m")
    return f"Claimed {task.id} ({task.subject})"


def complete_task(task_id: str) -> str:
    """完成任务，自动解锁下游依赖任务"""
    task = load_task(task_id)
    if task.status != "in_progress":
        return f"Task {task_id} is {task.status}, cannot complete"
    
    task.status = "completed"
    save_task(task)
    
    # 查找被解锁的任务
    unblocked = [t.subject for t in list_tasks()
                 if t.status == "pending" and t.blockedBy and can_start(t.id)]
    
    print(f"  \033[32m[complete] {task.subject} ✓\033[0m")
    msg = f"Completed {task.id} ({task.subject})"
    if unblocked:
        msg += f"\nUnblocked: {', '.join(unblocked)}"
        print(f"  \033[33m[unblocked] {', '.join(unblocked)}\033[0m")
    return msg


# ═══════════════════════════════════════════════════════════
#  Memory System Functions (minimal for context)
# ═══════════════════════════════════════════════════════════

def _parse_frontmatter(text: str) -> tuple[dict, str]:
    """Parse YAML frontmatter from memory files."""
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


def read_memory_index() -> str:
    """Read MEMORY.md index."""
    if not MEMORY_INDEX.exists():
        return ""
    text = MEMORY_INDEX.read_text().strip()
    return text if text else ""


def list_memory_files() -> list[dict]:
    """List all memory files with metadata."""
    result = []
    for f in sorted(MEMORY_DIR.glob("*.md")):
        if f.name == "MEMORY.md":
            continue
        raw = f.read_text()
        meta, body = _parse_frontmatter(raw)
        result.append({
            "filename": f.name,
            "name": meta.get("name", f.stem),
            "description": meta.get("description", ""),
            "type": meta.get("type", "user"),
            "body": body,
        })
    return result


# ═══════════════════════════════════════════════════════════
#  Prompt Sections
# ═══════════════════════════════════════════════════════════

PROMPT_SECTIONS = {
    "identity": "You are a coding agent. Act, don't explain.",
    "tools": "Available tools: bash, read_file, write_file, "
             "create_task, list_tasks, get_task, claim_task, complete_task.",
    "workspace": f"Working directory: {WORKDIR}",
    "memory": "Relevant memories are injected below when available.",
}


def assemble_system_prompt(context: dict) -> str:
    """Select and join prompt sections based on current context."""
    sections = [
        PROMPT_SECTIONS["identity"],
        PROMPT_SECTIONS["tools"],
        PROMPT_SECTIONS["workspace"]
    ]
    memories = context.get("memories", "")
    if memories:
        sections.append(f"Relevant memories:\n{memories}")
    return "\n\n".join(sections)


_last_context_key = None
_last_prompt = None


def get_system_prompt(context: dict) -> str:
    """Cache wrapper — reassemble only when context changes."""
    global _last_context_key, _last_prompt
    key = json.dumps(context, sort_keys=True, ensure_ascii=False, default=str)
    if key == _last_context_key and _last_prompt:
        print("  \033[90m[cache hit] system prompt unchanged\033[0m")
        return _last_prompt
    _last_context_key = key
    _last_prompt = assemble_system_prompt(context)
    return _last_prompt


# ═══════════════════════════════════════════════════════════
#  Basic Tools
# ═══════════════════════════════════════════════════════════

def safe_path(p: str) -> Path:
    path = (WORKDIR / p).resolve()
    if not path.is_relative_to(WORKDIR):
        raise ValueError(f"Path escapes workspace: {p}")
    return path


def run_bash(command: str) -> str:
    try:
        r = subprocess.run(command, shell=True, cwd=WORKDIR,
                           capture_output=True, text=True, timeout=120)
        out = (r.stdout + r.stderr).strip()
        return out[:50000] if out else "(no output)"
    except subprocess.TimeoutExpired:
        return "Error: Timeout (120s)"


def run_read(path: str, limit: int | None = None) -> str:
    try:
        lines = safe_path(path).read_text().splitlines()
        if limit and limit < len(lines):
            lines = lines[:limit] + [f"... ({len(lines) - limit} more lines)"]
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


def run_write(path: str, content: str) -> str:
    try:
        file_path = safe_path(path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content)
        return f"Wrote {len(content)} bytes to {path}"
    except Exception as e:
        return f"Error: {e}"


# ═══════════════════════════════════════════════════════════
#  Task Tools
# ═══════════════════════════════════════════════════════════

def run_create_task(subject: str, description: str = "",
                    blockedBy: list[str] | None = None) -> str:
    """创建任务的工具函数"""
    task = create_task(subject, description, blockedBy)
    deps = f" (blockedBy: {', '.join(blockedBy)})" if blockedBy else ""
    print(f"  \033[34m[create] {task.subject}{deps}\033[0m")
    return f"Created {task.id}: {task.subject}{deps}"


def run_list_tasks() -> str:
    """列出所有任务的工具函数"""
    tasks = list_tasks()
    if not tasks:
        return "No tasks. Use create_task to add some."
    lines = []
    for t in tasks:
        icon = {"pending": "○", "in_progress": "●", "completed": "✓"}.get(t.status, "?")
        deps = f" (blockedBy: {', '.join(t.blockedBy)})" if t.blockedBy else ""
        owner = f" [{t.owner}]" if t.owner else ""
        lines.append(f"  {icon} {t.id}: {t.subject} [{t.status}]{owner}{deps}")
    return "\n".join(lines)


def run_get_task(task_id: str) -> str:
    """获取任务详情的工具函数"""
    try:
        return get_task(task_id)
    except FileNotFoundError:
        return f"Error: Task {task_id} not found"


def run_claim_task(task_id: str) -> str:
    """认领任务的工具函数"""
    return claim_task(task_id, owner="agent")


def run_complete_task(task_id: str) -> str:
    """完成任务的工具函数"""
    return complete_task(task_id)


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
            "name": "create_task",
            "description": "Create a new task with optional blockedBy dependencies.",
            "parameters": {
                "type": "object",
                "properties": {
                    "subject": {"type": "string", "description": "Task title"},
                    "description": {"type": "string", "description": "Detailed description"},
                    "blockedBy": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of task IDs this task depends on"
                    }
                },
                "required": ["subject"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "list_tasks",
            "description": "List all tasks with status, owner, and dependencies.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_task",
            "description": "Get full details of a specific task by ID.",
            "parameters": {
                "type": "object",
                "properties": {"task_id": {"type": "string"}},
                "required": ["task_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "claim_task",
            "description": "Claim a pending task. Sets owner, changes status to in_progress.",
            "parameters": {
                "type": "object",
                "properties": {"task_id": {"type": "string"}},
                "required": ["task_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "complete_task",
            "description": "Complete an in-progress task. Reports unblocked downstream tasks.",
            "parameters": {
                "type": "object",
                "properties": {"task_id": {"type": "string"}},
                "required": ["task_id"]
            }
        }
    }
]

TOOL_HANDLERS = {
    "bash": run_bash,
    "read_file": run_read,
    "write_file": run_write,
    "create_task": run_create_task,
    "list_tasks": run_list_tasks,
    "get_task": run_get_task,
    "claim_task": run_claim_task,
    "complete_task": run_complete_task,
}


# ═══════════════════════════════════════════════════════════
#  Context Update
# ═══════════════════════════════════════════════════════════

def update_context(context: dict, messages: list) -> dict:
    """Derive context from real state."""
    memories = ""
    if MEMORY_INDEX.exists():
        content = MEMORY_INDEX.read_text().strip()
        if content:
            memories = content
    
    return {
        "enabled_tools": list(TOOL_HANDLERS.keys()),
        "workspace": str(WORKDIR),
        "memories": memories,
    }


# ═══════════════════════════════════════════════════════════
#  agent_loop
# ═══════════════════════════════════════════════════════════

def agent_loop(messages: list, context: dict):
    """Main loop with task tool support."""
    system = get_system_prompt(context)
    
    while True:
        full_messages = [
            {"role": "system", "content": system},
        ] + messages
        
        try:
            response = client.chat.completions.create(
                model=MODEL,
                messages=full_messages,
                tools=BASE_TOOLS,
                tool_choice="auto",
                max_tokens=4000,
                temperature=0.7,
            )
        except Exception as e:
            messages.append({"role": "assistant", "content": f"[Error] {type(e).__name__}: {e}"})
            return

        choice = response.choices[0]
        messages.append(choice.message.model_dump(mode="json"))
        
        if not choice.message.tool_calls:
            return

        results = []
        for tool_call in choice.message.tool_calls:
            tool_name = tool_call.function.name
            arguments = json.loads(tool_call.function.arguments)
            
            print(f"\n\033[36m🔧 Tool Call: {tool_name}\033[0m")
            print(f"   Arguments: {json.dumps(arguments, ensure_ascii=False)[:200]}")
            
            handler = TOOL_HANDLERS.get(tool_name)
            if handler:
                try:
                    output = handler(**arguments)
                    print(f"\033[32m✓ Tool executed successfully\033[0m")
                    print(f"   Output: {str(output)[:300]}")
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
        
        context = update_context(context, messages)
        system = get_system_prompt(context)


def extract_final_response(messages: list) -> str:
    """Extract final text response from conversation history."""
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
    print("s12: Task System with Ollama + OpenAI SDK")
    print(f"API URL: {base_url}")
    print(f"Model: {MODEL}")
    print(f"Working Directory: {WORKDIR}")
    print(f"Tasks Directory: {TASKS_DIR}")
    print("=" * 70)
    print("\n任务系统已启用:")
    print("  📋 create_task - 创建新任务")
    print("  📋 list_tasks - 列出所有任务")
    print("  📋 get_task - 查看任务详情")
    print("  📋 claim_task - 认领任务")
    print("  📋 complete_task - 完成任务（自动解锁下游任务）")
    
    memories = list_memory_files()
    if memories:
        print(f"\n当前记忆 ({len(memories)} 条):")
        for mem in memories:
            desc_preview = mem['description'][:50] + "..." if len(mem['description']) > 50 else mem['description']
            print(f"  • {mem['name']} ({mem['type']}): {desc_preview}")
    else:
        print("\n尚无记忆。说出你的偏好，我会记住！")
    
    print("\n可用工具: bash, read_file, write_file, create_task, list_tasks, get_task, claim_task, complete_task")
    print("\n输入问题，回车发送。输入 q 退出。\n")

    history = []
    context = update_context({}, [])
    
    while True:
        try:
            query = input("\033[36ms12 >> \033[0m")
        except (EOFError, KeyboardInterrupt):
            print("\n再见！")
            break
            
        if query.strip().lower() in ("q", "exit", ""):
            break
        
        history.append({"role": "user", "content": query})
        agent_loop(history, context)
        
        final_response = extract_final_response(history)
        if final_response:
            print(f"\n\033[32m🤖 Assistant:\033[0m {final_response}")
        print()