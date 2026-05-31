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
