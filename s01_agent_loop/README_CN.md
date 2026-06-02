# s01：智能体循环

## 教学内容

每个 AI 编程智能体的核心循环。本项目的所有其他内容都建立在这个循环之上。

## 核心设计：智能体循环

```python
while True:
    response = LLM(messages, tools)
    messages.append(response)

    if response.stop_reason != "tool_use":
        return   # 模型决定以文本回复，而非工具调用

    for tool_call in response:
        output = execute(tool_call)
        messages.append(tool_result(output))
```

模型被赋予工具（它可以调用的函数）。当模型决定使用工具时，智能体执行该工具并将结果反馈回对话中。这个过程不断重复，直到模型产生文本回复而非另一个工具调用。
具体到s01的代码，LLM返回要执行的命令，例如“ls -l”， harness通过run_bash函数中的如下语句执行命令：

```python
        r = subprocess.run(command, shell=True, cwd=os.getcwd(),
                           capture_output=True, text=True, timeout=120)
```

## 设计决策

- **最小化工具集**：此步骤仅包含 `bash`。一个工具足以演示循环。
- **危险命令拦截**：一个简单的拒绝列表阻止 `rm -rf /` 等灾难性命令。这虽然原始，但尽早确立了这个理念。
- **输出截断**：将工具输出限制在 50,000 个字符以内，防止上下文爆炸。
- **超时保护**：shell 命令超时时间为 120 秒。

## 两种 SDK 变体

每个模块提供两种实现：

| 文件 | SDK | 备注 |
|------|-----|-------|
| `code_anthropic_api.py` | Anthropic Messages API | `base_url` 不能包含 `/v1` |
| `code_openai_api.py` | OpenAI Chat Completions API | `base_url` 必须包含 `/v1` |

## 尝试如下prompt

1. `Create a file called hello.py that prints "Hello, World!"`
2. `List all Python files in this directory`
3. `What is the current git branch?`
