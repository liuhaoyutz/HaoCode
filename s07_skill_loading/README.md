# s07: Skill Loading

## What It Teaches

A two-layer knowledge injection system. Skills are markdown files containing domain knowledge or workflows. The agent can see skill summaries cheaply and load full content on demand.

## Key Design: Two-Layer Loading

```
Layer 1 (always present, cheap):
  System prompt includes:
    - agent-builder: Build and deploy AI agents
    - code-review: Review code for quality and security
    - ...

Layer 2 (on demand, expensive):
  Agent calls load_skill("code-review")
    → Full SKILL.md content injected as tool_result
```

Notes:
1. The `skills/` directory contains pre-installed skills.
2. The `_scan_skills` function is called when the program starts. It scans all skills in the `skills/` directory, extracts each skill's `name`, `description`, and `raw` (the full content of SKILL.md), and registers them as entries in `SKILL_REGISTRY[name]`. Note that `content` holds the complete SKILL.md content (i.e., `raw`). This way, as soon as the program starts, it knows which skills are available (name, description) and has their full content (raw).
3. The `build_system` function constructs the system prompt. It calls `list_skills` to extract each skill's `name` and `description` (but not `content`) from `SKILL_REGISTRY` and injects them into the system prompt. This is the first layer of loading.
4. The system prompt instructs the LLM that it can call the `load_skill` tool to load a skill's full content. The `load_skill` tool's handler function extracts the corresponding skill's `content` from `SKILL_REGISTRY` and injects it into the message list. The LLM uses this skill in the next round of conversation. This is the second layer of loading.

## Design Decisions

- **Frontmatter parsing**: Skills use YAML frontmatter (`---` blocks) for metadata (name, description). The parser extracts these without external dependencies.
- **File-system-based registry**: Skills live in a `skills/` directory. `scan_skills()` reads them at startup. No database, no API — just files.
- **Layer 1 is free**: Skill names + one-line descriptions cost ~100 tokens. Useful skills can cost thousands. The two-layer design optimizes context usage.
- **Markdown as the universal format**: Skills are plain `.md` files. Any user can create one without learning a new DSL.

## Try these prompts

1. `What skills are available?`
2. `Load the code-review skill and follow its instructions`
3. `I need to do a code review -- load the relevant skill first`
