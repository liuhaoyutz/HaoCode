# s02: Tool Use

## What It Teaches

Expanding the agent with multiple tools and a dispatch pattern. Moves from a single `bash` tool to a proper tool framework.

## Key Design: Tool Dispatch Table

```python
TOOLS = [
    {"name": "bash", ...},
    {"name": "read_file", ...},
    {"name": "write_file", ...},
    {"name": "edit_file", ...},
    {"name": "glob", ...},
]

TOOL_HANDLERS = {
    "bash": run_bash,
    "read_file": run_read,
    "write_file": run_write,
    "edit_file": run_edit,
    "glob": run_glob,
}
```

The agent loop looks up the tool name in `TOOL_HANDLERS` and dispatches execution. This pattern scales to any number of tools without changing the loop logic.

Note that the line `output = handler(**block.input)` uses dictionary unpacking syntax:

```python
# Example 1: read_file
block.input = {"path": "config.py", "limit": 50}
handler = run_read

# **block.input expands to keyword arguments
handler(**block.input)
# Equivalent to:
run_read(path="config.py", limit=50)
```

## Design Decisions

- **`safe_path()`**: All file operations resolve paths through a security check before touching disk. Prevents the agent from escaping the workspace directory (`../../etc/passwd` attacks).
- **`edit_file` uses exact string matching**: Instead of line numbers, the agent provides the exact old string to replace. This is more natural for LLMs but requires the agent to reproduce text verbatim.
- **`glob` for discovery**: The agent can explore the file system before reading, which is critical for tasks like "find where auth logic is defined."

## Try these prompts

1. `Read the file README.md and tell me what this project is about`
2. `Create a file called test.py that prints "hello", then read it back`
3. `Find all Python files in this directory`
4. `Read both README.md and requirements.txt, then create a summary file`
