#!/usr/bin/env python3
"""
s10_system_prompt_ollama_openai.py - System Prompt with Caching

运行时系统提示组装系统，支持动态缓存。

Features:
  + Dynamic prompt assembly from sections
  + Deterministic caching based on context
  + Real-state detection (memory files, tools, workspace)
  + Conditional section loading

Builds on s09 (memory system). Usage:
    pip install openai python-dotenv
    ollama pull qwen3.6
    python s10_system_prompt_ollama_openai.py

    # Optional: .env with OPENAI_BASE_URL=http://localhost:11434/v1
"""

import json
import os
import subprocess
import time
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
MODEL = os.getenv("MODEL_ID", "qwen3.6")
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

# 记忆类型
MEMORY_TYPES = ["user", "feedback", "project", "reference"]

# 压缩配置参数
CONTEXT_LIMIT = 50000
KEEP_RECENT = 3
PERSIST_THRESHOLD = 30000
MAX_REACTIVE_RETRIES = 1
CONSOLIDATE_THRESHOLD = 10

# 子代理系统提示
SUB_SYSTEM = (
    f"You are a coding agent at {WORKDIR}. "
    "Complete the task you were given, then return a concise summary. "
    "Do not delegate further. Use available tools to accomplish the task."
)


# ═══════════════════════════════════════════════════════════
#  Prompt Sections Definition
# ═══════════════════════════════════════════════════════════

PROMPT_SECTIONS = {
    "identity": (
        "You are a coding agent. Act, don't explain. "
        "Use available tools to accomplish tasks efficiently."
    ),
    "tools": "Available tools: bash, read_file, write_file, edit_file, glob, todo_write, task, load_skill",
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
    """
    Select and join prompt sections based on current context.
    
    Always loaded: identity, tools, workspace, planning, delegation, skills
    Conditional: memory (when MEMORY.md has content)
    """
    sections = []
    
    # Always loaded sections
    sections.append(PROMPT_SECTIONS["identity"])
    sections.append(PROMPT_SECTIONS["tools"])
    sections.append(PROMPT_SECTIONS["workspace"])
    sections.append(PROMPT_SECTIONS["planning"])
    sections.append(PROMPT_SECTIONS["delegation"])
    sections.append(PROMPT_SECTIONS["skills"])
    
    # Conditional - memory loaded when MEMORY.md exists and has content
    memories = context.get("memories", "")
    if memories:
        sections.append(f"## Relevant Memories\n{memories}")
    
    return "\n\n".join(sections)


# ═══════════════════════════════════════════════════════════
#  Cached System Prompt
# ═══════════════════════════════════════════════════════════

_last_context_key = None
_last_prompt = None


def get_system_prompt(context: dict) -> str:
    """
    Cache wrapper — reassemble only when context changes.
    
    Uses json.dumps for deterministic serialization, not Python's hash()
    which has process randomization and fails on nested dicts/lists.
    """
    global _last_context_key, _last_prompt
    
    # Generate deterministic cache key
    key = json.dumps(context, sort_keys=True, ensure_ascii=False, default=str)
    
    # Cache hit
    if key == _last_context_key and _last_prompt:
        print("  \033[90m[cache hit] system prompt unchanged\033[0m")
        return _last_prompt
    
    # Cache miss - reassemble
    _last_context_key = key
    _last_prompt = assemble_system_prompt(context)
    
    # Debug output
    loaded = ["identity", "tools", "workspace", "planning", "delegation", "skills"]
    if context.get("memories"):
        loaded.append("memory")
    print(f"  \033[32m[assembled] sections: {', '.join(loaded)}\033[0m")
    
    return _last_prompt


def reset_prompt_cache():
    """Reset the prompt cache (useful for testing)."""
    global _last_context_key, _last_prompt
    _last_context_key = None
    _last_prompt = None


# ═══════════════════════════════════════════════════════════
#  Context Update - Real State Detection
# ═══════════════════════════════════════════════════════════

def update_context(context: dict, messages: list) -> dict:
    """
    Derive context from real state: which tools exist, whether memory files exist.
    
    Args:
        context: Previous context (unused, reserved for future incremental updates)
        messages: Conversation history (unused, reserved for future analysis)
    
    Returns:
        Updated context dictionary with current system state
    """
    # Check memory index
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
#  Helper Functions
# ═══════════════════════════════════════════════════════════

def extract_text(content) -> str:
    """Extract text from message content (OpenAI format)."""
    if not content:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        texts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                texts.append(block.get("text", ""))
            elif hasattr(block, "type") and block.type == "text":
                texts.append(getattr(block, "text", ""))
        return "\n".join(texts)
    return str(content)


def extract_text_from_message(msg: dict) -> str:
    """从消息中安全提取文本内容（OpenAI 格式）"""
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
#  Memory System Functions
# ═══════════════════════════════════════════════════════════

def _parse_frontmatter(text: str) -> tuple[dict, str]:
    """Parse YAML frontmatter from memory/skill files."""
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

    # Collect recent user text for context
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

    # Build catalog of name + description for LLM to choose from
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
            model=MODEL,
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

    # Fallback: keyword matching on name + description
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
    """Extract new memories from recent dialogue. Runs after each turn."""
    print("\033[90m[Memory: checking for new memories...]\033[0m")
    
    # Collect recent conversation text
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

    # Check existing memories to avoid duplicates
    existing = list_memory_files()
    existing_desc = "\n".join(f"- {m['name']}: {m['description']}" for m in existing) if existing else "(none)"

    prompt = (
        "Extract user preferences, constraints, or project facts from this dialogue.\n"
        "Return a JSON array. Each item: {name, type, description, body}.\n"
        "- name: short kebab-case identifier (e.g. 'user-preference-tabs')\n"
        "- type: one of 'user' (user preference), 'feedback' (guidance), "
        "'project' (project fact), 'reference' (external pointer)\n"
        "- description: one-line summary for index lookup (max 80 chars)\n"
        "- body: full detail in markdown\n"
        "If nothing new or already covered by existing memories, return [].\n\n"
        f"Existing memories:\n{existing_desc}\n\n"
        f"Dialogue:\n{dialogue[:3000]}"
    )

    try:
        response = client.chat.completions.create(
            model=MODEL,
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
    """Merge duplicate/stale memories. Triggered when file count ≥ threshold."""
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
            model=MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=3000,
            temperature=0.3,
        )
        response_text = response.choices[0].message.content.strip()
        match = re.search(r'\[.*\]', response_text, re.DOTALL)
        if not match:
            return
        items = json.loads(match.group())

        # Remove old memory files (keep MEMORY.md)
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
    if not SKILL_REGISTRY:
        return "(no skills found)"
    return "\n".join(f"- **{s['name']}**: {s['description']}" for s in SKILL_REGISTRY.values())

def load_skill(name: str) -> str:
    skill = SKILL_REGISTRY.get(name)
    if not skill:
        return f"Skill not found: {name}"
    return skill["content"]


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
    try:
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
]


def spawn_subagent(description: str) -> str:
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
#  Context Compaction Functions (OpenAI adapted)
# ═══════════════════════════════════════════════════════════

def estimate_size(msgs): return len(str(msgs))

def snip_compact(msgs, mx=50):
    if len(msgs) <= mx: return msgs
    return msgs[:3] + [{"role": "user", "content": f"[snipped {len(msgs)-mx} msgs]"}] + msgs[-(mx-3):]

def micro_compact(msgs):
    """Compact old tool results (OpenAI format)."""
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
    """Manage tool result budget (OpenAI format)."""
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
        model=MODEL,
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

def reactive_compact(msgs):
    write_transcript(msgs)
    summary = summarize_history(msgs)
    return [{"role": "user", "content": f"[Reactive compact]\n\n{summary}"}, *msgs[-5:]]


# ═══════════════════════════════════════════════════════════
#  agent_loop — with dynamic system prompt
# ═══════════════════════════════════════════════════════════

def agent_loop(messages: list, context: dict):
    """Main loop — uses assembled system prompt instead of hardcoded SYSTEM."""
    reactive_retries = 0
    system = get_system_prompt(context)
    
    while True:
        # Save pre-compression snapshot for memory extraction
        pre_compress = messages.copy()
        
        # Compression pipeline
        messages = tool_result_budget(messages)
        messages = snip_compact(messages)
        messages = micro_compact(messages)
        
        if estimate_size(messages) > CONTEXT_LIMIT:
            print("[auto compact]")
            messages = compact_history(messages)
        
        # Build full messages with system prompt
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
            reactive_retries = 0
        except Exception as e:
            error_msg = str(e).lower()
            if ("prompt_too_long" in error_msg or "too many tokens" in error_msg) and reactive_retries < MAX_REACTIVE_RETRIES:
                print("[reactive compact]")
                messages = reactive_compact(messages)
                reactive_retries += 1
                continue
            raise
        
        choice = response.choices[0]
        messages.append(choice.message.model_dump(mode="json"))
        
        if not choice.message.tool_calls:
            # Extract memories from pre-compression snapshot
            extract_memories(pre_compress)
            consolidate_memories()
            return
        
        # Process tool calls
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
        
        # Re-evaluate context and prompt after each tool round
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
    print("s10: System Prompt — Runtime Assembly with Caching (OpenAI SDK)")
    print(f"API URL: {base_url}")
    print(f"Model: {MODEL}")
    print(f"Working Directory: {WORKDIR}")
    print("=" * 70)
    print("\n动态系统提示特性:")
    print("  📦 模块化 sections - identity, tools, workspace, planning, delegation, skills, memory")
    print("  💾 智能缓存 - context 不变时复用提示")
    print("  🔍 真实状态检测 - 检查文件系统")
    print("  🎯 条件加载 - 有记忆时才注入记忆 section")
    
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
            query = input("\033[36ms10 >> \033[0m")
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