# s10：系统提示词组装

## 教学内容

从模块化段落动态构建系统提示词。系统提示词不是一个静态字符串——它根据上下文（活跃技能、已加载记忆、已连接 MCP 服务器、当前工作目录）动态调整。

## 核心设计：基于段落的组装

```python
PROMPT_SECTIONS = {
    "identity": "你是一个编程智能体...",
    "workspace": f"工作目录：{WORKDIR}",
}

def assemble_system_prompt(context):
    sections = [
        PROMPT_SECTIONS["identity"],
        "可用工具：...",
        PROMPT_SECTIONS["workspace"],
        f"当前时间：{datetime.now()}",
        f"技能：{list_skills()}",
    ]
    if context.get("memories"):
        sections.append(f"记忆：\n{context['memories']}")
    if mcp_clients:
        sections.append(f"MCP 服务器：{mcp_clients}")
    return "\n\n".join(sections)
```

注意：
1、每次会话前，先调用get_system_prompt函数，该函数首先检查context有没有变化，如果没有变化，直接返回缓存的system prompt。
如果context有变化，则调用assemble_system_prompt，根据新的context重新组装system prompt，并返回新的system prompt。
2、assemble_system_prompt函数按section组装system prompt，必须存在的section有identity、tools、workspace、planning、delegation、skills，
只有memory section是有选择性加载的，只有当MEMORY.md存在且有内容，才加载memory section。
3、每轮LLM对话后，调用update_context更新context，然后调用get_system_prompt重新取得system prompt。

## 设计决策

- **段落按重要性排序**：身份和工具信息放在最前面，动态状态（记忆、MCP）放在后面。模型更关注较早的 tokens。
- **每轮重新组装**：提示词在每次 LLM 调用前重建，而非缓存。这意味着新加载的技能和记忆会立即出现。
- **context 字典是唯一状态**：`context = {"memories": "...", "connected_mcp": [...]}`——所有动态段落数据通过一个对象流转。
- **时间始终是最新的**：提示词中的 `datetime.now()`。智能体无需 tool call 就能知道当前时间。

## 尝试如下prompt

1. `Read the file README.md` (observe the three always-loaded sections)
2. `Create a file called .memory/MEMORY.md with content "- [test](test.md) — test memory"` (write a memory index)
3. `Read the file code.py` (observe whether the memory section appears)
