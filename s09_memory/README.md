# s09: Memory System

## What It Teaches

Persistent memory across sessions. The agent learns from past conversations and recalls relevant information in future sessions. Implemented as a file-based knowledge base with an LLM-driven extraction pipeline.

## Key Design: MEMORY.md Index

```
At session start:
  1. Read .memory/MEMORY.md → inject into system prompt
  2. Read .memory/*.md files → inject named memories

After each turn:
  1. LLM evaluates: "Should anything be remembered?"
  2. If yes, LLM generates the memory content
  3. Write to .memory/{topic}.md
  4. Update MEMORY.md index
```

Notes:
1. Each memory corresponds to a `.md` file under the `.memory/` directory, with YAML frontmatter (`name` / `description` / `type`).
2. The `.memory/MEMORY.md` file is the index of all memory files — one link per line — and is injected into the SYSTEM prompt.
3. The `write_memory_file` function creates a memory file, then calls `_rebuild_index` to update `MEMORY.md`.
4. The `_rebuild_index` function reads all memory files in the `.memory/` directory and regenerates `MEMORY.md`.
5. In the main loop, before each LLM call:
   (1) `build_system` is called to recreate the system prompt, which calls `read_memory_index` to read `MEMORY.md` and inject it into the system prompt.
   (2) `load_memories` is then called, which invokes `select_relevant_memories` to use the LLM to select the most relevant memory files based on the last 3 user messages, then uses `read_memory_file` to read their content and inject it into the system prompt.
6. In the main loop, after the entire session ends (a session may span multiple LLM calls; the following are only executed after the final round):
   (1) `extract_memories` is called, which uses the LLM to extract new user preferences, constraints, or project facts from the recent conversation, then calls `write_memory_file` to persist them as memory files and update `MEMORY.md`.
   (2) `consolidate_memories` is called. When the number of memory files reaches a threshold (10), it uses the LLM to automatically merge duplicate memories, delete stale ones, and keep the memory library lean and effective (this process deletes all old files first, then creates new ones).

## Design Decisions

- **Memory is opt-in by the model**: The model itself decides what to remember. The system just asks "should you save anything?" after each interaction. This avoids the system guessing what matters.
- **Semantic topic files, not chronological logs**: Memories are organized by topic (e.g., `debugging.md`, `patterns.md`) rather than by timestamp. This makes retrieval more useful.
- **MEMORY.md as an index**: A single file lists all memory topics. It's always included in the system prompt (up to 2000 chars). Topic files are loaded on demand.
- **Memories are plain markdown**: Human-readable, editable outside the agent. The knowledge base is not a black box.

## Try these prompts 
enter across multiple turns, observe memory accumulation and loading:

1. `I prefer using tabs for indentation, not spaces. Remember that.`
2. `Create a Python file called test.py` (observe whether the Agent uses tabs)
3. `What did I tell you about my preferences?` (observe whether the Agent remembers)
4. `I also prefer single quotes over double quotes for strings.`
