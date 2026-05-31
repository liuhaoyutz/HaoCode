# s19：MCP 插件系统

## 教学内容

用于动态工具发现的模型上下文协议（Model Context Protocol，MCP）模式。外部 MCP 服务器暴露工具，智能体可以在运行时发现并调用它们。

## 核心设计：工具命名空间

```
MCP 服务器 "docs" 暴露：  search, get_version
MCP 服务器 "deploy" 暴露： trigger, status

连接后，智能体看到：
  mcp__docs__search
  mcp__docs__get_version
  mcp__deploy__trigger
  mcp__deploy__status
```

## 设计决策

- **`mcp__{server}__{tool}` 命名约定**：双下划线分隔符避免与内置工具冲突。前缀使 MCP 工具在日志中易于识别。
- **`normalize_mcp_name()`**：将服务器和工具名称清理为 `[a-zA-Z0-9_-]`。防止通过 MCP 工具名称中的特殊字符进行注入。
- **动态工具池组装**：`assemble_tool_pool()` 在每次 LLM 调用前将内置工具与所有连接的 MCP 工具合并。新连接的服务器立即可用。
- **用于演示的模拟服务器**：`docs` 和 `deploy` 是硬编码的模拟 MCP 服务器。在实际实现中，这些将是与外部进程或 HTTP 端点的实时连接。

## 尝试如下prompt

1. `Connect to the docs MCP server and search for something`
2. `Connect to the deploy server and trigger a deployment`
3. `Connect both servers — what tools are now available?`
