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

MCP本质上是一个允许客户端动态发现并调用远程服务器所暴露的tool、resource、prompt的协议。
由于这是教学代码，MCPClient类简化了真实的 MCP 协议通信，只保留了核心概念，其中的3个成员函数定义如下：
1. __init__ - 初始化

```python
def __init__(self, name: str):
    self.name = name              # 服务器名称，如 "docs", "deploy"
    self.tools: list[dict] = []   # 存储工具定义
    self._handlers: dict[str, callable] = {}  # 存储工具处理函数
```

2. register - 注册工具（替代网络发现）

```python
def register(self, tool_defs: list[dict], handlers: dict[str, callable]):
    self.tools = tool_defs        # 工具定义（名称、参数等）
    self._handlers = handlers      # 对应的处理函数
```

真实 MCP：通过网络请求发现工具
简化版：直接注册

3. call_tool - 调用工具

```python
def call_tool(self, tool_name: str, args: dict) -> str:
    handler = self._handlers.get(tool_name)
    if not handler:
        return f"MCP error: unknown tool '{tool_name}'"
    try:
        return handler(**args)
    except Exception as e:
        return f"MCP error: {e}"
```

使用示例
创建并注册一个 MCP 服务器
1. 创建 MCP 客户端

```python
mcp = MCPClient("docs")
```

2. 注册工具（模拟从服务器发现）

```python
mcp.register(
    tool_defs=[
        {
            "name": "search",
            "description": "Search documentation",
            "inputSchema": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"]
            }
        },
        {
            "name": "get_version",
            "description": "Get API version",
            "inputSchema": {"type": "object", "properties": {}}
        }
    ],
    handlers={
        "search": lambda query: f"Found results for '{query}'",
        "get_version": lambda: "API v2.1.0"
    }
)
```

3. 调用工具

```python
result = mcp.call_tool("search", {"query": "Python"})
print(result)  # "Found results for 'Python'"
```

真实 MCP 的流程（简化版未实现）

```python
class RealMCPClient:
    def discover_tools(self, server_url: str):
        """通过网络发现工具"""
        response = requests.get(f"{server_url}/tools/list")
        return response.json()

    def call_tool(self, tool_name: str, args: dict):
        """通过网络调用工具"""
        response = requests.post(
            f"{server_url}/tools/{tool_name}/call",
            json=args
        )
        return response.json()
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
