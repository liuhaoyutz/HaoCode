#!/usr/bin/env python3
"""
s08_context_compact_ollama_openai.py - Context Compact with Ollama + OpenAI SDK

四层上下文压缩系统：
  L1: snip_compact — trim middle messages when count > 50
  L2: micro_compact — replace old tool_results with placeholders
  L3: tool_result_budget — persist large results to disk
  L4: compact_history — LLM full summary (1 API call)

  Emergency: reactive_compact — when API returns prompt_too_long

Builds on s07 (skill loading). Usage:
    pip install openai python-dotenv
    ollama pull qwen3.6
    python s08_context_compact_ollama_openai.py

    # Optional: .env with OPENAI_BASE_URL=http://localhost:11434/v1
"""

import json
import os
import subprocess
import time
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
SKILLS_DIR = WORKDIR / "skills"
TRANSCRIPT_DIR = WORKDIR / ".transcripts"
TOOL_RESULTS_DIR = WORKDIR / ".task_outputs" / "tool-results"
TASKS_DIR = WORKDIR / ".tasks"

# 创建必要的目录
TASKS_DIR.mkdir(exist_ok=True)
TRANSCRIPT_DIR.mkdir(parents=True, exist_ok=True)
TOOL_RESULTS_DIR.mkdir(parents=True, exist_ok=True)

# 子代理系统提示
SUB_SYSTEM = (
    f"You are a coding agent at {WORKDIR}. "
    "Complete the task you were given, then return a concise summary. "
    "Do not delegate further. Use available tools to accomplish the task."
)

# ========== 压缩配置参数 ==========
CONTEXT_LIMIT = 50000      # 上下文限制（字符数）
KEEP_RECENT = 3            # 保留最近 N 条工具结果
PERSIST_THRESHOLD = 30000  # 持久化阈值（30KB）
MAX_REACTIVE_RETRIES = 1   # 应急压缩最大重试次数


# ═══════════════════════════════════════════════════════════
#  Skill Loading System (from s07)
# ═══════════════════════════════════════════════════════════

def _parse_frontmatter(text: str) -> tuple[dict, str]:
    """Parse YAML frontmatter from SKILL.md."""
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
#  Build System Prompt
# ═══════════════════════════════════════════════════════════

def build_system() -> str:
    catalog = list_skills()
    return (
        f"You are a coding agent at {WORKDIR}. "
        f"Skills available:\n{catalog}\n"
        "Use load_skill to get full details when needed.\n\n"
        "For multi-step tasks, use todo_write to plan first.\n"
        "For complex sub-problems, use task to spawn a subagent.\n"
        "Use compact to manually trigger context compression."
    )

SYSTEM = build_system()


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
            else:
                output = f"Unknown: {tool_name}"
            
            results.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": output
            })
        
        if results:
            messages.extend(results)
    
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
#  Context Compaction Functions (L1-L4)
# ═══════════════════════════════════════════════════════════

def estimate_size(messages):
    """估算消息列表的字符数"""
    return len(str(messages))


# L1: snipCompact — trim middle messages
def snip_compact(messages, max_messages=50):
    """裁剪中间消息，保留开头和结尾"""
    if len(messages) <= max_messages:
        return messages
    keep_head, keep_tail = 3, max_messages - 3
    snipped = len(messages) - keep_head - keep_tail
    return messages[:keep_head] + [{"role": "user", "content": f"[snipped {snipped} messages]"}] + messages[-keep_tail:]


# L2: microCompact — old result placeholders
def collect_tool_results(messages):
    """收集所有工具结果（OpenAI 格式）"""
    blocks = []
    for mi, msg in enumerate(messages):
        if msg.get("role") != "assistant":
            continue
        tool_calls = msg.get("tool_calls")
        if not tool_calls:
            continue
        for bi, tc in enumerate(tool_calls):
            blocks.append((mi, bi, tc))
    return blocks

def micro_compact(messages):
    """将旧的工具调用结果替换为占位符（OpenAI 格式）"""
    # OpenAI 格式中，工具结果在 role="tool" 的消息中
    tool_messages = []
    for mi, msg in enumerate(messages):
        if msg.get("role") == "tool":
            tool_messages.append((mi, msg))
    
    if len(tool_messages) <= KEEP_RECENT:
        return messages
    
    for _, msg in tool_messages[:-KEEP_RECENT]:
        content = msg.get("content", "")
        if len(content) > 120:
            msg["content"] = "[Earlier tool result compacted. Re-run if needed.]"
    
    return messages


# L3: toolResultBudget — persist large results to disk
def persist_large_output(tool_call_id, output):
    """持久化大输出到磁盘"""
    if len(output) <= PERSIST_THRESHOLD:
        return output
    TOOL_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path = TOOL_RESULTS_DIR / f"{tool_call_id}.txt"
    if not path.exists():
        path.write_text(output)
    return f"<persisted-output>\nFull output: {path}\nPreview:\n{output[:2000]}\n</persisted-output>"

def tool_result_budget(messages, max_bytes=200_000):
    """管理工具结果的总大小（OpenAI 格式）"""
    # OpenAI 格式中，工具结果在 role="tool" 的消息中
    tool_msgs = [msg for msg in messages if msg.get("role") == "tool"]
    
    total = sum(len(str(msg.get("content", ""))) for msg in tool_msgs)
    
    if total <= max_bytes:
        return messages
    
    # 按大小排序，优先压缩最大的
    ranked = sorted(tool_msgs, key=lambda m: len(str(m.get("content", ""))), reverse=True)
    
    for msg in ranked:
        if total <= max_bytes:
            break
        content = str(msg.get("content", ""))
        if len(content) <= PERSIST_THRESHOLD:
            continue
        tid = msg.get("tool_call_id", "unknown")
        msg["content"] = persist_large_output(tid, content)
        total = sum(len(str(m.get("content", ""))) for m in tool_msgs)
    
    return messages


# L4: autoCompact — LLM full summary
def write_transcript(messages):
    """保存完整对话日志"""
    TRANSCRIPT_DIR.mkdir(parents=True, exist_ok=True)
    path = TRANSCRIPT_DIR / f"transcript_{int(time.time())}.jsonl"
    with path.open("w") as f:
        for msg in messages:
            f.write(json.dumps(msg, default=str) + "\n")
    return path

def summarize_history(messages):
    """使用 LLM 总结对话历史（OpenAI 格式）"""
    conversation = json.dumps(messages, default=str)[:80000]
    prompt = ("Summarize this coding-agent conversation so work can continue.\n"
              "Preserve: 1. current goal, 2. key findings/decisions, 3. files read/changed, "
              "4. remaining work, 5. user constraints.\nBe compact but concrete.\n\n" + conversation)
    
    response = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=2000,
        temperature=0.5,
    )
    
    return response.choices[0].message.content.strip() or "(empty summary)"

def compact_history(messages):
    """主动压缩：LLM 总结"""
    transcript_path = write_transcript(messages)
    print(f"\033[90m[transcript saved: {transcript_path}]\033[0m")
    summary = summarize_history(messages)
    return [{"role": "user", "content": f"[Compacted]\n\n{summary}"}]


# Emergency: reactiveCompact — on API error
def reactive_compact(messages):
    """应急压缩：总结 + 保留最近5条消息"""
    transcript_path = write_transcript(messages)
    print(f"\033[90m[transcript saved: {transcript_path}]\033[0m")
    summary = summarize_history(messages)
    return [{"role": "user", "content": f"[Reactive compact]\n\n{summary}"}, *messages[-5:]]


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
            "description": "Load the full content of a skill by name.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "compact",
            "description": "Summarize earlier conversation to free context space.",
            "parameters": {
                "type": "object",
                "properties": {"focus": {"type": "string"}},
                "required": []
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

def trigger_hooks_sub(tool_name: str, arguments: dict):
    """子代理的钩子触发"""
    DENY_LIST = ["rm -rf /", "sudo", "shutdown", "reboot"]
    for pattern in DENY_LIST:
        if tool_name == "bash" and pattern in arguments.get("command", ""):
            print(f"\n\033[31m⛔ Blocked: '{pattern}'\033[0m")
            return "Permission denied"
    return None


# ═══════════════════════════════════════════════════════════
#  agent_loop — with full compaction pipeline
# ═══════════════════════════════════════════════════════════

def agent_loop(messages: list):
    reactive_retries = 0
    
    while True:
        # 压缩管道：L3 → L1 → L2 (0 API calls, cheap first)
        messages = tool_result_budget(messages)    # L3: 持久化大输出
        messages = snip_compact(messages)          # L1: 裁剪中间消息
        messages = micro_compact(messages)         # L2: 旧结果占位符
        
        # 如果仍然超过限制，使用 L4 LLM 总结
        if estimate_size(messages) > CONTEXT_LIMIT:
            print("\033[33m[auto compact]\033[0m")
            messages = compact_history(messages)
        
        # 构建完整消息（包含系统提示）
        full_messages = [
            {"role": "system", "content": SYSTEM},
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
                print("\033[31m[reactive compact]\033[0m")
                messages = reactive_compact(messages)
                reactive_retries += 1
                continue
            raise
        
        choice = response.choices[0]
        messages.append(choice.message.model_dump(mode="json"))
        
        # 如果没有工具调用，结束循环
        if not choice.message.tool_calls:
            return
        
        # 处理工具调用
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
            
            # 处理 compact 工具（主动压缩）
            if tool_name == "compact":
                print("\033[33m[compact tool triggered]\033[0m")
                messages = compact_history(messages)
                results.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": "[Compacted. Conversation history has been summarized.]"
                })
                messages.extend(results)
                break  # 重新开始循环
            
            # 权限检查（简化版）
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
            
            # 执行工具
            handler = TOOL_HANDLERS.get(tool_name)
            if handler:
                try:
                    output = handler(**arguments)
                    print(f"\033[32m✓ Tool executed successfully\033[0m")
                    output_preview = str(output)[:300]
                    if output_preview:
                        print(f"   Output: {output_preview}{'...' if len(str(output)) > 300 else ''}")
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
        else:
            # 正常路径：没有调用 compact
            if results:
                messages.extend(results)
            continue
        
        # compact 被调用，结果已添加，继续循环
        continue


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
    print("s08: Context Compact with Ollama + OpenAI SDK")
    print(f"API URL: {base_url}")
    print(f"Model: {MODEL}")
    print(f"Working Directory: {WORKDIR}")
    print("=" * 70)
    print("\n四层上下文压缩系统:")
    print("  📦 L1: snip_compact - 裁剪中间消息")
    print("  🔖 L2: micro_compact - 旧结果占位符")
    print("  💾 L3: tool_result_budget - 持久化大输出")
    print("  🤖 L4: compact_history - LLM 智能总结")
    print("  🚨 Emergency: reactive_compact - API 错误恢复")
    print("\n可用工具:")
    print("  • bash, read_file, write_file, edit_file, glob")
    print("  • todo_write - 任务规划")
    print("  • task - 子代理委派")
    print("  • load_skill - 加载技能")
    print("  • compact - 手动触发压缩")
    print("\n输入问题，回车发送。输入 q 退出。\n")

    history = []
    
    while True:
        try:
            query = input("\033[36ms08 >> \033[0m")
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