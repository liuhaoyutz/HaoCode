#!/usr/bin/env python3
"""
s11_error_recovery_ollama_openai.py - Error Recovery with Ollama + OpenAI SDK (FIXED)

修复：
  + 增强 write_file 工具描述
  + 添加更明确的系统提示
  + 改进工具调用指导
"""

import json
import os
import subprocess
import time
import random
import re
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
base_url = os.getenv("OPENAI_BASE_URL") or "http://localhost:11434/v1"
client = OpenAI(base_url=base_url, api_key=os.getenv("OPENAI_API_KEY") or "ollama")
PRIMARY_MODEL = os.getenv("MODEL_ID", "qwen3.6")
FALLBACK_MODEL = os.getenv("FALLBACK_MODEL_ID")
WORKDIR = Path.cwd()

# 目录配置
MEMORY_DIR = WORKDIR / ".memory"
MEMORY_INDEX = MEMORY_DIR / "MEMORY.md"
SKILLS_DIR = WORKDIR / "skills"
TRANSCRIPT_DIR = WORKDIR / ".transcripts"
TOOL_RESULTS_DIR = WORKDIR / ".task_outputs" / "tool-results"
TASKS_DIR = WORKDIR / ".tasks"

# 创建必要的目录
MEMORY_DIR.mkdir(exist_ok=True)
TASKS_DIR.mkdir(exist_ok=True)
TRANSCRIPT_DIR.mkdir(parents=True, exist_ok=True)
TOOL_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
SKILLS_DIR.mkdir(exist_ok=True)

# ========== 错误恢复配置 ==========
DEFAULT_MAX_TOKENS = 4000
ESCALATED_MAX_TOKENS = 16000
MAX_RECOVERY_RETRIES = 3
MAX_RETRIES = 10
BASE_DELAY_MS = 500
MAX_CONSECUTIVE_529 = 3
CONTINUATION_PROMPT = (
    "Output token limit hit. Resume directly — "
    "no apology, no recap. Pick up mid-thought."
)

# 压缩配置参数
CONTEXT_LIMIT = 50000
KEEP_RECENT = 3
PERSIST_THRESHOLD = 30000
CONSOLIDATE_THRESHOLD = 10


# ═══════════════════════════════════════════════════════════
#  Prompt Sections Definition
# ═══════════════════════════════════════════════════════════

PROMPT_SECTIONS = {
    "identity": (
        "You are a coding agent. Act, don't explain. "
        "Use available tools to accomplish tasks efficiently.\n"
        "When using write_file, you MUST provide BOTH 'path' AND 'content' arguments."
    ),
    "tools": (
        "Available tools:\n"
        "- bash: Execute shell commands (requires 'command')\n"
        "- read_file: Read file contents (requires 'path')\n"
        "- write_file: Write content to file (requires 'path' AND 'content')\n"
        "- edit_file: Edit file (requires 'path', 'old_text', 'new_text')\n"
        "- glob: Find files (requires 'pattern')\n"
        "- todo_write: Plan tasks (requires 'todos' array)\n"
        "- task: Spawn subagent (requires 'description')\n"
        "- load_skill: Load skill (requires 'name')"
    ),
    "workspace": f"Working directory: {WORKDIR}",
    "planning": (
        "For multi-step tasks, use todo_write to plan first. "
        "Update status as you go (pending → in_progress → completed)."
    ),
    "delegation": (
        "For complex sub-problems, use the task tool to spawn a subagent. "
        "Subagents work independently and return only final results."
    ),
    "skills": "Use load_skill to get detailed guidance when needed.",
    "memory": "Relevant memories are injected below when available.",
}


def assemble_system_prompt(context: dict) -> str:
    """Select and join prompt sections based on current context."""
    sections = []
    sections.append(PROMPT_SECTIONS["identity"])
    sections.append(PROMPT_SECTIONS["tools"])
    sections.append(PROMPT_SECTIONS["workspace"])
    sections.append(PROMPT_SECTIONS["planning"])
    sections.append(PROMPT_SECTIONS["delegation"])
    sections.append(PROMPT_SECTIONS["skills"])
    
    memories = context.get("memories", "")
    if memories:
        sections.append(f"## Relevant Memories\n{memories}")
    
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
    
    loaded = ["identity", "tools", "workspace", "planning", "delegation", "skills"]
    if context.get("memories"):
        loaded.append("memory")
    print(f"  \033[32m[assembled] sections: {', '.join(loaded)}\033[0m")
    return _last_prompt


# ═══════════════════════════════════════════════════════════
#  Memory System Functions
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


def write_memory_file(name: str, mem_type: str, description: str, body: str):
    """Write a single memory file with YAML frontmatter."""
    slug = name.lower().replace(" ", "-").replace("/", "-")
    filename = f"{slug}.md"
    filepath = MEMORY_DIR / filename
    content = f"---\nname: {name}\ndescription: {description}\ntype: {mem_type}\n---\n\n{body}\n"
    filepath.write_text(content)
    _rebuild_index()
    print(f"\033[90m[Memory saved: {filename}]\033[0m")
    return filepath


def _rebuild_index():
    """Rebuild MEMORY.md index from all memory files."""
    lines = []
    for f in sorted(MEMORY_DIR.glob("*.md")):
        if f.name == "MEMORY.md":
            continue
        raw = f.read_text()
        meta, body = _parse_frontmatter(raw)
        name = meta.get("name", f.stem)
        desc = meta.get("description", body.split("\n")[0][:80])
        lines.append(f"- [{name}]({f.name}) — {desc}")
    MEMORY_INDEX.write_text("\n".join(lines) + "\n" if lines else "")


def read_memory_index() -> str:
    """Read MEMORY.md index."""
    if not MEMORY_INDEX.exists():
        return ""
    text = MEMORY_INDEX.read_text().strip()
    return text if text else ""


def read_memory_file(filename: str) -> str | None:
    """Read a single memory file's full content."""
    path = MEMORY_DIR / filename
    if not path.exists():
        return None
    return path.read_text()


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


def select_relevant_memories(messages: list, max_items: int = 5) -> list[str]:
    """Select relevant memory filenames by matching recent conversation."""
    files = list_memory_files()
    if not files:
        return []

    recent_texts = []
    for msg in reversed(messages):
        if msg.get("role") == "user":
            content = extract_text_from_message(msg)
            if content:
                recent_texts.append(content)
            if len(recent_texts) >= 3:
                break
    recent = " ".join(reversed(recent_texts))[:2000]

    if not recent.strip():
        return []

    catalog_lines = []
    for i, f in enumerate(files):
        catalog_lines.append(f"{i}: {f['name']} — {f['description']}")
    catalog = "\n".join(catalog_lines)

    prompt = (
        "Given the recent conversation and the memory catalog below, "
        "select the indices of memories that are clearly relevant. "
        "Return ONLY a JSON array of integers, e.g. [0, 3]. "
        "If none are relevant, return [].\n\n"
        f"Recent conversation:\n{recent}\n\n"
        f"Memory catalog:\n{catalog}"
    )

    try:
        response = client.chat.completions.create(
            model=PRIMARY_MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=200,
            temperature=0.3,
        )
        response_text = response.choices[0].message.content.strip()
        match = re.search(r'\[.*?\]', response_text, re.DOTALL)
        if match:
            indices = json.loads(match.group())
            selected = []
            for idx in indices:
                if isinstance(idx, int) and 0 <= idx < len(files):
                    selected.append(files[idx]["filename"])
                    if len(selected) >= max_items:
                        break
            return selected
    except Exception:
        pass

    keywords = [w.lower() for w in recent.split() if len(w) > 3]
    selected = []
    for f in files:
        text = (f["name"] + " " + f["description"]).lower()
        if any(kw in text for kw in keywords):
            selected.append(f["filename"])
            if len(selected) >= max_items:
                break
    return selected


def load_memories(messages: list) -> str:
    """Load relevant memory content for injection into context."""
    selected_files = select_relevant_memories(messages)
    if not selected_files:
        return ""

    parts = ["<relevant_memories>"]
    for filename in selected_files:
        content = read_memory_file(filename)
        if content:
            parts.append(content)
    parts.append("</relevant_memories>")
    return "\n\n".join(parts)


def extract_memories(messages: list):
    """Extract new memories from recent dialogue."""
    print("\033[90m[Memory: checking for new memories...]\033[0m")
    
    dialogue_parts = []
    for msg in messages[-10:]:
        role = msg.get("role", "?")
        content = extract_text_from_message(msg)
        if content and content.strip():
            dialogue_parts.append(f"{role}: {content[:500]}")
    
    dialogue = "\n".join(dialogue_parts)
    if not dialogue.strip():
        print("\033[90m[Memory: no dialogue to process]\033[0m")
        return

    existing = list_memory_files()
    existing_desc = "\n".join(f"- {m['name']}: {m['description']}" for m in existing) if existing else "(none)"

    prompt = (
        "Extract user preferences, constraints, or project facts from this dialogue.\n"
        "Return a JSON array. Each item: {name, type, description, body}.\n"
        "- name: short kebab-case identifier (e.g. 'user-preference-tabs')\n"
        "- type: one of 'user', 'feedback', 'project', 'reference'\n"
        "- description: one-line summary for index lookup (max 80 chars)\n"
        "- body: full detail in markdown\n"
        "If nothing new or already covered by existing memories, return [].\n\n"
        f"Existing memories:\n{existing_desc}\n\n"
        f"Dialogue:\n{dialogue[:3000]}"
    )

    try:
        response = client.chat.completions.create(
            model=PRIMARY_MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=1000,
            temperature=0.3,
        )
        response_text = response.choices[0].message.content.strip()
        match = re.search(r'\[.*\]', response_text, re.DOTALL)
        if not match:
            return
        items = json.loads(match.group())
        if not items:
            return
        count = 0
        for mem in items:
            name = mem.get("name", f"memory_{int(time.time())}")
            mem_type = mem.get("type", "user")
            desc = mem.get("description", "")
            body = mem.get("body", "")
            if desc and body:
                write_memory_file(name, mem_type, desc, body)
                count += 1
        if count:
            print(f"\n\033[32m[Memory: extracted {count} new memories!]\033[0m")
    except Exception as e:
        print(f"\033[31m[Memory: extraction error: {e}]\033[0m")


def consolidate_memories():
    """Merge duplicate/stale memories."""
    files = list_memory_files()
    if len(files) < CONSOLIDATE_THRESHOLD:
        return

    catalog = "\n\n".join(
        f"## {f['filename']}\nname: {f['name']}\ndescription: {f['description']}\n{f['body']}"
        for f in files
    )

    prompt = (
        "Consolidate the following memory files. Rules:\n"
        "1. Merge duplicates into one\n"
        "2. Remove outdated/contradicted memories\n"
        "3. Keep the total under 30 memories\n"
        "4. Preserve important user preferences above all\n"
        "Return a JSON array. Each item: {name, type, description, body}.\n\n"
        f"{catalog[:16000]}"
    )

    try:
        response = client.chat.completions.create(
            model=PRIMARY_MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=3000,
            temperature=0.3,
        )
        response_text = response.choices[0].message.content.strip()
        match = re.search(r'\[.*\]', response_text, re.DOTALL)
        if not match:
            return
        items = json.loads(match.group())

        for f in MEMORY_DIR.glob("*.md"):
            if f.name != "MEMORY.md":
                f.unlink()

        for mem in items:
            name = mem.get("name", f"memory_{int(time.time())}")
            mem_type = mem.get("type", "user")
            desc = mem.get("description", "")
            body = mem.get("body", "")
            if desc and body:
                write_memory_file(name, mem_type, desc, body)

        print(f"\n\033[33m[Memory: consolidated {len(files)} → {len(items)} memories]\033[0m")
    except Exception:
        pass


# ═══════════════════════════════════════════════════════════
#  Skill Loading System
# ═══════════════════════════════════════════════════════════

SKILL_REGISTRY: dict[str, dict] = {}

def _scan_skills():
    """Scan skills directory for skill files."""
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
    """List all available skills."""
    if not SKILL_REGISTRY:
        return "(no skills found)"
    return "\n".join(f"- **{s['name']}**: {s['description']}" for s in SKILL_REGISTRY.values())

def load_skill(name: str) -> str:
    """Load the full content of a skill by name."""
    skill = SKILL_REGISTRY.get(name)
    if not skill:
        return f"Skill not found: {name}"
    return skill["content"]


# ═══════════════════════════════════════════════════════════
#  Helper Functions
# ═══════════════════════════════════════════════════════════

def extract_text_from_message(msg: dict) -> str:
    """Extract text from a message safely (OpenAI format)."""
    content = msg.get("content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        texts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                texts.append(block.get("text", ""))
        return " ".join(texts)
    return ""


# ═══════════════════════════════════════════════════════════
#  Tool Implementations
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
    """写入文件内容 - 必须同时提供 path 和 content"""
    try:
        if not content:
            return "Error: content parameter is required and cannot be empty"
        file_path = safe_path(path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content)
        return f"Wrote {len(content)} bytes to {path}"
    except Exception as e:
        return f"Error: {e}"


def run_edit(path: str, old_text: str, new_text: str) -> str:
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
    for i, t in enumerate(todos):
        if "content" not in t or "status" not in t:
            return f"Error: todos[{i}] missing 'content' or 'status'"
        if t["status"] not in ("pending", "in_progress", "completed"):
            return f"Error: todos[{i}] has invalid status '{t['status']}'"
    tasks_file = TASKS_DIR / "current_todos.json"
    tasks_file.write_text(json.dumps(todos, indent=2, ensure_ascii=False))
    lines = ["\n\033[33m## Current Tasks\033[0m"]
    for t in todos:
        icon = {"pending": " ", "in_progress": "\033[36m▸\033[0m", "completed": "\033[32m✓\033[0m"}[t["status"]]
        lines.append(f"  [{icon}] {t['content']}")
    print("\n".join(lines))
    return f"Updated {len(todos)} tasks"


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
            "description": "Write content to file. Requires BOTH 'path' AND 'content'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path to write"},
                    "content": {"type": "string", "description": "Content to write to file"}
                },
                "required": ["path", "content"]
            }
        }
    },
]


def spawn_subagent(description: str) -> str:
    print(f"\n\033[35m[Subagent spawned]\033[0m")
    print(f"\033[90mTask: {description[:200]}\033[0m")
    
    messages = [
        {"role": "system", "content": "Complete the task, return concise summary."},
        {"role": "user", "content": description}
    ]
    
    for turn in range(30):
        try:
            response = client.chat.completions.create(
                model=PRIMARY_MODEL,
                messages=messages,
                tools=SUBAGENT_TOOLS,
                tool_choice="auto",
                max_tokens=2000,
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
            
            handler = TOOL_HANDLERS.get(tool_name)
            if handler:
                try:
                    output = handler(**arguments)
                    print(f"  \033[90m[sub] {tool_name}: {str(output)[:100]}\033[0m")
                except Exception as e:
                    output = f"Error: {e}"
            else:
                output = f"Unknown: {tool_name}"
            
            results.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": output
            })
        
        if results:
            messages.extend(results)
    
    result = extract_text_from_message(messages[-1]) if messages else ""
    if not result:
        for msg in reversed(messages):
            if msg.get("role") == "assistant":
                result = extract_text_from_message(msg)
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
            "description": "Write content to a file. IMPORTANT: You MUST provide BOTH 'path' AND 'content' parameters.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path to write to"},
                    "content": {"type": "string", "description": "Content to write to the file"}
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
            "description": "Create and manage a task list.",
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
            "description": "Launch a subagent to handle a subtask.",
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
            "description": "Load the full content of a skill by name.",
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
#  Context Compaction Functions
# ═══════════════════════════════════════════════════════════

def estimate_size(msgs): return len(str(msgs))

def snip_compact(msgs, mx=50):
    if len(msgs) <= mx: return msgs
    return msgs[:3] + [{"role": "user", "content": f"[snipped {len(msgs)-mx} msgs]"}] + msgs[-(mx-3):]

def micro_compact(msgs):
    tool_messages = [(i, msg) for i, msg in enumerate(msgs) if msg.get("role") == "tool"]
    if len(tool_messages) <= KEEP_RECENT:
        return msgs
    for _, msg in tool_messages[:-KEEP_RECENT]:
        content = msg.get("content", "")
        if len(content) > 120:
            msg["content"] = "[Earlier tool result compacted. Re-run if needed.]"
    return msgs

def persist_large(tool_call_id, output):
    if len(output) <= PERSIST_THRESHOLD:
        return output
    TOOL_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    p = TOOL_RESULTS_DIR / f"{tool_call_id}.txt"
    if not p.exists():
        p.write_text(output)
    return f"<persisted-output>\nFull: {p}\nPreview:\n{output[:2000]}\n</persisted-output>"

def tool_result_budget(msgs, mx=200_000):
    tool_msgs = [msg for msg in msgs if msg.get("role") == "tool"]
    total = sum(len(str(msg.get("content", ""))) for msg in tool_msgs)
    if total <= mx:
        return msgs
    
    ranked = sorted(tool_msgs, key=lambda m: len(str(m.get("content", ""))), reverse=True)
    for msg in ranked:
        if total <= mx:
            break
        content = str(msg.get("content", ""))
        if len(content) <= PERSIST_THRESHOLD:
            continue
        tid = msg.get("tool_call_id", "unknown")
        msg["content"] = persist_large(tid, content)
        total = sum(len(str(m.get("content", ""))) for m in tool_msgs)
    return msgs

def write_transcript(msgs):
    TRANSCRIPT_DIR.mkdir(parents=True, exist_ok=True)
    p = TRANSCRIPT_DIR / f"transcript_{int(time.time())}.jsonl"
    with p.open("w") as f:
        for m in msgs:
            f.write(json.dumps(m, default=str) + "\n")
    return p

def summarize_history(msgs):
    conv = json.dumps(msgs, default=str)[:80000]
    response = client.chat.completions.create(
        model=PRIMARY_MODEL,
        messages=[{"role": "user", "content": 
            "Summarize this coding-agent conversation so work can continue.\n"
            "Preserve: 1. current goal, 2. key findings, 3. files changed, 4. remaining work, 5. user constraints.\n\n" + conv}],
        max_tokens=2000,
        temperature=0.5,
    )
    return response.choices[0].message.content.strip()

def compact_history(msgs):
    write_transcript(msgs)
    summary = summarize_history(msgs)
    return [{"role": "user", "content": f"[Compacted]\n\n{summary}"}]

def reactive_compact(messages: list) -> list:
    """Emergency compact — keep last 5 messages."""
    print("  \033[31m[reactive compact] trimming to last 5 messages\033[0m")
    tail = messages[-5:]
    return [{"role": "user",
             "content": "[Reactive compact] Earlier conversation trimmed. "
                        "Continue from where you left off."}, *tail]


# ═══════════════════════════════════════════════════════════
#  Error Recovery Components
# ═══════════════════════════════════════════════════════════

class RecoveryState:
    def __init__(self):
        self.has_escalated = False
        self.recovery_count = 0
        self.consecutive_529 = 0
        self.has_attempted_reactive_compact = False
        self.current_model = PRIMARY_MODEL


def retry_delay(attempt, retry_after=None):
    if retry_after:
        return retry_after
    base = min(BASE_DELAY_MS * (2 ** attempt), 32000) / 1000
    jitter = random.uniform(0, base * 0.25)
    return base + jitter


def with_retry(fn, state: RecoveryState):
    for attempt in range(MAX_RETRIES):
        try:
            result = fn()
            state.consecutive_529 = 0
            return result
        except Exception as e:
            name = type(e).__name__
            msg = str(e).lower()

            if "ratelimit" in name.lower() or "429" in msg:
                delay = retry_delay(attempt)
                print(f"  \033[33m[429 rate limit] retry {attempt+1}/{MAX_RETRIES},"
                      f" wait {delay:.1f}s\033[0m")
                time.sleep(delay)
                continue

            if "overloaded" in name.lower() or "529" in msg or "overloaded" in msg:
                state.consecutive_529 += 1
                if state.consecutive_529 >= MAX_CONSECUTIVE_529:
                    if FALLBACK_MODEL:
                        state.current_model = FALLBACK_MODEL
                        state.consecutive_529 = 0
                        print(f"  \033[31m[529 x{MAX_CONSECUTIVE_529}]"
                              f" switching to {FALLBACK_MODEL}\033[0m")
                    else:
                        state.consecutive_529 = 0
                        print(f"  \033[31m[529 x{MAX_CONSECUTIVE_529}]"
                              f" no FALLBACK_MODEL_ID configured, continuing retry\033[0m")
                delay = retry_delay(attempt)
                print(f"  \033[33m[529 overloaded] retry {attempt+1}/{MAX_RETRIES},"
                      f" wait {delay:.1f}s\033[0m")
                time.sleep(delay)
                continue

            raise
    raise RuntimeError(f"Max retries ({MAX_RETRIES}) exceeded")


def is_prompt_too_long_error(e: Exception) -> bool:
    msg = str(e).lower()
    return (("prompt" in msg and "long" in msg)
            or "prompt_is_too_long" in msg
            or "context_length_exceeded" in msg
            or "max_context_window" in msg
            or "maximum context length" in msg)


# ═══════════════════════════════════════════════════════════
#  agent_loop
# ═══════════════════════════════════════════════════════════

def agent_loop(messages: list, context: dict):
    system = get_system_prompt(context)
    state = RecoveryState()
    max_tokens = DEFAULT_MAX_TOKENS

    while True:
        pre_compress = messages.copy()
        
        messages = tool_result_budget(messages)
        messages = snip_compact(messages)
        messages = micro_compact(messages)
        
        if estimate_size(messages) > CONTEXT_LIMIT:
            print("[auto compact]")
            messages = compact_history(messages)

        full_messages = [
            {"role": "system", "content": system},
        ] + messages

        try:
            response = with_retry(
                lambda mt=max_tokens, mdl=state.current_model:
                    client.chat.completions.create(
                        model=mdl,
                        messages=full_messages,
                        tools=BASE_TOOLS,
                        tool_choice="auto",
                        max_tokens=mt,
                        temperature=0.7,
                    ),
                state)
        except Exception as e:
            if is_prompt_too_long_error(e):
                if not state.has_attempted_reactive_compact:
                    print("  \033[31m[prompt_too_long] triggering reactive compact\033[0m")
                    messages = reactive_compact(messages)
                    state.has_attempted_reactive_compact = True
                    continue
                print("  \033[31m[unrecoverable] still too long after compact\033[0m")
                messages.append({"role": "assistant", 
                                 "content": "[Error] Context too large, cannot continue."})
                return

            name = type(e).__name__
            print(f"  \033[31m[unrecoverable] {name}: {str(e)[:100]}\033[0m")
            messages.append({"role": "assistant", 
                             "content": f"[Error] {name}: {str(e)[:200]}"})
            return

        choice = response.choices[0]
        
        if choice.finish_reason == "length":
            if not state.has_escalated:
                max_tokens = ESCALATED_MAX_TOKENS
                state.has_escalated = True
                print(f"  \033[33m[max_tokens] escalating"
                      f" {DEFAULT_MAX_TOKENS} -> {ESCALATED_MAX_TOKENS}\033[0m")
                continue
            
            messages.append(choice.message.model_dump(mode="json"))
            if state.recovery_count < MAX_RECOVERY_RETRIES:
                messages.append({"role": "user", "content": CONTINUATION_PROMPT})
                state.recovery_count += 1
                print(f"  \033[33m[max_tokens] continuation"
                      f" {state.recovery_count}/{MAX_RECOVERY_RETRIES}\033[0m")
                continue
            print("  \033[31m[max_tokens] recovery limit reached\033[0m")
            return

        messages.append(choice.message.model_dump(mode="json"))

        if not choice.message.tool_calls:
            extract_memories(pre_compress)
            consolidate_memories()
            return

        results = []
        permission_denied = False
        
        for tool_call in choice.message.tool_calls:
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
            
            print(f"\n\033[36m🔧 Tool Call: {tool_name}\033[0m")
            print(f"   Arguments: {json.dumps(arguments, ensure_ascii=False)[:200]}")
            
            # Validate write_file arguments
            if tool_name == "write_file":
                if "content" not in arguments:
                    error_msg = "Missing 'content' parameter. write_file requires both 'path' and 'content'."
                    print(f"\033[31m✗ {error_msg}\033[0m")
                    results.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": error_msg
                    })
                    continue
                if not arguments.get("content"):
                    error_msg = "Empty 'content' parameter. write_file requires non-empty content."
                    print(f"\033[31m✗ {error_msg}\033[0m")
                    results.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": error_msg
                    })
                    continue
            
            # Simple permission check
            DENY_LIST = ["rm -rf /", "sudo", "shutdown", "reboot"]
            if tool_name == "bash":
                for pattern in DENY_LIST:
                    if pattern in arguments.get("command", ""):
                        print(f"\n\033[31m⛔ Blocked: '{pattern}'\033[0m")
                        results.append({
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "content": f"Permission denied: {pattern}"
                        })
                        permission_denied = True
                        continue
            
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
    print("s11: Error Recovery with Ollama + OpenAI SDK (FIXED)")
    print(f"API URL: {base_url}")
    print(f"Primary Model: {PRIMARY_MODEL}")
    print(f"Fallback Model: {FALLBACK_MODEL or '(not configured)'}")
    print(f"Working Directory: {WORKDIR}")
    print("=" * 70)
    print("\n错误恢复系统:")
    print("  🔄 Path 1: max_tokens → escalate, continuation prompt")
    print("  🔄 Path 2: prompt_too_long → reactive compact (keep last 5)")
    print("  🔄 Path 3: 429/529 → exponential backoff + model fallback")
    
    memories = list_memory_files()
    if memories:
        print(f"\n当前记忆 ({len(memories)} 条):")
        for mem in memories:
            desc_preview = mem['description'][:50] + "..." if len(mem['description']) > 50 else mem['description']
            print(f"  • {mem['name']} ({mem['type']}): {desc_preview}")
    else:
        print("\n尚无记忆。说出你的偏好，我会记住！")
    
    print("\n可用工具: bash, read_file, write_file, edit_file, glob, todo_write, task, load_skill")
    print("\n输入问题，回车发送。输入 q 退出。\n")

    history = []
    context = update_context({}, [])
    
    while True:
        try:
            query = input("\033[36ms11 >> \033[0m")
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