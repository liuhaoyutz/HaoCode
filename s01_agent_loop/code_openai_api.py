#!/usr/bin/env python3
"""
s01_agent_loop - Qwen3.6 via Ollama (OpenAI SDK)

Ollama supports the OpenAI-compatible chat completions API,
not the Anthropic messages API. This uses the OpenAI SDK
pointed at Ollama's local endpoint.

The entire secret of an AI coding agent in one pattern:

    while stop_reason == "tool_use":
        response = LLM(messages, tools)
        execute tools
        append results

    +----------+      +-------+      +---------+
    |   User   | ---> |  LLM  | ---> |  Tool   |
    |  prompt  |      |       |      | execute |
    +----------+      +---+---+      +----+----+
       |                  ^               |
       |                  |   tool_result |
       |                  +-----+---------+
       |                    (loop continues)

This is the core loop: feed tool results back to the model
until the model decides to stop.

Usage:
    pip install openai python-dotenv
    ollama pull qwen3.6
    python s01_agent_loop/code_qwen3.6.py

    # Optional: .env with OPENAI_BASE_URL=http://localhost:11434/v1
"""

import json
import os
import subprocess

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

# OpenAI接口的base_url必须带"v1"，SDK不会自动补上"v1"，没有会出错
base_url = os.getenv("OPENAI_BASE_URL") or "http://localhost:11434/v1"
client = OpenAI(base_url=base_url, api_key=os.getenv("OPENAI_API_KEY") or "ollama",)
MODEL = os.getenv("MODEL_ID", "qwen3.6")

SYSTEM = f"You are a coding agent at {os.getcwd()}. Use bash to solve tasks. Act, don't explain."

# ── Tool definition ──
TOOLS = [{
    "type": "function",
    "function": {
        "name": "bash",
        "description": "Run a shell command.",
        "parameters": {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
        },
    },
}]


# ── Tool execution ──
def run_bash(command: str) -> str:
    dangerous = ["rm -rf /", "sudo", "shutdown", "reboot", "> /dev/"]
    if any(d in command for d in dangerous):
        return "Error: Dangerous command blocked"
    try:
        r = subprocess.run(command, shell=True, cwd=os.getcwd(),
                           capture_output=True, text=True, timeout=120)
        out = (r.stdout + r.stderr).strip()
        return out[:50000] if out else "(no output)"
    except subprocess.TimeoutExpired:
        return "Error: Timeout (120s)"
    except (FileNotFoundError, OSError) as e:
        return f"Error: {e}"


# ── The core pattern ──
def agent_loop(messages: list):
    while True:
        response = client.chat.completions.create(
            model=MODEL,
            messages=messages,
            tools=TOOLS,
            max_tokens=8000,
        )

        choice = response.choices[0]
        # Append assistant turn
        messages.append(choice.message.model_dump(mode="json"))

        # If the model didn't call a tool, we're done
        if not choice.message.tool_calls:
            return

        # Execute each tool call, feed results back
        for tc in choice.message.tool_calls:
            args = json.loads(tc.function.arguments)
            cmd = args["command"]
            print(f"\033[33m$ {cmd}\033[0m")
            output = run_bash(cmd)
            print(output[:200])
            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": output,
            })


# ── Entry point ──
if __name__ == "__main__":
    print("s01: Agent Loop (Qwen3.6 via Ollama)")
    print("输入问题，回车发送。输入 q 退出。\n")

    history = []
    while True:
        try:
            query = input("\033[36ms01 >> \033[0m")
        except (EOFError, KeyboardInterrupt):
            break
        if query.strip().lower() in ("q", "exit", ""):
            break
        history.append({"role": "user", "content": query})
        agent_loop(history)
        # Print the model's final text response
        last = history[-1]
        if last.get("role") == "assistant" and last.get("content"):
            print(last["content"])
        print()
