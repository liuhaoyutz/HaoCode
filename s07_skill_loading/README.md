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

## Design Decisions

- **Frontmatter parsing**: Skills use YAML frontmatter (`---` blocks) for metadata (name, description). The parser extracts these without external dependencies.
- **File-system-based registry**: Skills live in a `skills/` directory. `scan_skills()` reads them at startup. No database, no API — just files.
- **Layer 1 is free**: Skill names + one-line descriptions cost ~100 tokens. Useful skills can cost thousands. The two-layer design optimizes context usage.
- **Markdown as the universal format**: Skills are plain `.md` files. Any user can create one without learning a new DSL.

## Try these prompts

1. `What skills are available?`
2. `Load the code-review skill and follow its instructions`
3. `I need to do a code review -- load the relevant skill first`
