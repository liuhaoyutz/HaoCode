#!/usr/bin/env python3
"""
s01_agent_loop - Qwen3.6 via Ollama (Anthropic SDK)
"""

import os
import subprocess
import httpx

try:
    import readline
    readline.parse_and_bind('set bind-tty-special-chars off')
    readline.parse_and_bind('set input-meta on')
    readline.parse_and_bind('set output-meta on')
    readline.parse_and_bind('set convert-meta off')
except ImportError:
    pass

from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv(override=True)

# Anthropic接口的base_url不能带/v1，Anthropic SDK会自动补上/v1
# 获取 base_url，自动处理可能的 /v1 后缀
base_url = os.getenv("ANTHROPIC_BASE_URL", "http://localhost:11434")
# 移除可能误加的 /v1 后缀
if base_url.endswith("/v1"):
    base_url = base_url[:-3]
elif base_url.endswith("/v1/"):
    base_url = base_url[:-4]

# 创建客户端，配置 http_client 避免代理问题
client = Anthropic(
    base_url=base_url,
    api_key=os.getenv("ANTHROPIC_API_KEY") or "ollama",
    http_client=httpx.Client(proxy=None, trust_env=False)  # 解决代理问题
)

MODEL = os.getenv("MODEL_ID", "qwen3.6")

SYSTEM = f"You are a coding agent at {os.getcwd()}. Use bash to solve tasks. Act, don't explain."

TOOLS = [{
    "name": "bash",
    "description": "Run a shell command.",
    "input_schema": {
        "type": "object",
        "properties": {"command": {"type": "string"}},
        "required": ["command"],
    },
}]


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


def agent_loop(messages: list):
    try:
        while True:
            response = client.messages.create(
                model=MODEL, 
                system=SYSTEM, 
                messages=messages,
                tools=TOOLS, 
                max_tokens=8000,
            )

            messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason != "tool_use":
                return

            for block in response.content:
                if block.type == "tool_use":
                    cmd = block.input["command"]
                    print(f"\033[33m$ {cmd}\033[0m")
                    output = run_bash(cmd)
                    print(output[:200])
                    messages.append({
                        "role": "user",
                        "content": [{
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": output,
                        }],
                    })
    except Exception as e:
        print(f"\033[31m错误: {e}\033[0m")
        messages.append({"role": "assistant", "content": f"执行出错: {e}"})


if __name__ == "__main__":
    print("s01: Agent Loop (Qwen3.6 via Ollama)")
    print(f"Ollama URL: {base_url}")
    print(f"Model: {MODEL}")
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
        
        # 提取并显示最终响应
        if history and history[-1]["role"] == "assistant":
            response_content = history[-1]["content"]
            if isinstance(response_content, list):
                for block in response_content:
                    if getattr(block, "type", None) == "text":
                        print(f"\n\033[32m{block.text}\033[0m")
            elif isinstance(response_content, str):
                print(f"\n\033[32m{response_content}\033[0m")
        print()