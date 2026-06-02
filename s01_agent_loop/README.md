# s01: Agent Loop

## What It Teaches

The core loop of every AI coding agent. Everything else in this project is built on top of this loop.

## Key Design: The Agent Loop

```python
while True:
    response = LLM(messages, tools)
    messages.append(response)

    if response.stop_reason != "tool_use":
        return   # Model decided to respond with text instead

    for tool_call in response:
        output = execute(tool_call)
        messages.append(tool_result(output))
```

The model is given tools (functions it can call). When the model decides to use a tool, the agent executes it and feeds the result back into the conversation. This repeats until the model produces a text response instead of another tool call.

In the s01 code specifically, the LLM returns a command to execute, such as `ls -l`. The harness executes it via the following statement in the `run_bash` function:

```python
        r = subprocess.run(command, shell=True, cwd=os.getcwd(),
                           capture_output=True, text=True, timeout=120)
```

## Design Decisions

- **Minimal tool set**: Only `bash` in this step. One tool is enough to demonstrate the loop.
- **Dangerous command blocking**: A simple deny list prevents catastrophic commands like `rm -rf /`. This is primitive but establishes the idea early.
- **Output truncation**: Limit tool output to 50,000 chars to prevent context blowup.
- **Timeout guard**: Shell commands time out at 120 seconds.

## Two SDK Variants

Each module provides two implementations:

| File | SDK | Notes |
|------|-----|-------|
| `code_anthropic_api.py` | Anthropic Messages API | `base_url` must NOT include `/v1` |
| `code_openai_api.py` | OpenAI Chat Completions API | `base_url` must include `/v1` |

## Try these prompts:

1. `Create a file called hello.py that prints "Hello, World!"`
2. `List all Python files in this directory`
3. `What is the current git branch?`
