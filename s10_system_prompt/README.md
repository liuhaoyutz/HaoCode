# s10: System Prompt Assembly

## What It Teaches

Dynamic system prompt construction from modular sections. The system prompt is not a static string — it adapts based on context (active skills, loaded memories, connected MCP servers, current working directory).

## Key Design: Section-Based Assembly

```python
PROMPT_SECTIONS = {
    "identity": "You are a coding agent...",
    "workspace": f"Working directory: {WORKDIR}",
}

def assemble_system_prompt(context):
    sections = [
        PROMPT_SECTIONS["identity"],
        "Available tools: ...",
        PROMPT_SECTIONS["workspace"],
        f"Current time: {datetime.now()}",
        f"Skills: {list_skills()}",
    ]
    if context.get("memories"):
        sections.append(f"Memories:\n{context['memories']}")
    if mcp_clients:
        sections.append(f"MCP servers: {mcp_clients}")
    return "\n\n".join(sections)
```

## Design Decisions

- **Sections are ordered by importance**: Identity and tools first, dynamic state (memories, MCP) later. The model pays more attention to early tokens.
- **Re-assembled every turn**: The prompt is reconstructed before each LLM call, not cached. This means newly loaded skills and memories appear immediately.
- **Context dictionary is the single state**: `context = {"memories": "...", "connected_mcp": [...]}` — all dynamic section data flows through one object.
- **Time is always current**: `datetime.now()` in the prompt. The agent always knows what time it is without a tool call.

## Try these prompts

1. `Read the file README.md` (observe the three always-loaded sections)
2. `Create a file called .memory/MEMORY.md with content "- [test](test.md) — test memory"` (write a memory index)
3. `Read the file code.py` (observe whether the memory section appears)
