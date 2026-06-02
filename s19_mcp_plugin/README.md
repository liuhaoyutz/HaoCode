# s19: MCP Plugin System

## What It Teaches

The Model Context Protocol (MCP) pattern for dynamic tool discovery. External MCP servers expose tools that the agent can discover and call at runtime.

## Key Design: Tool Namespacing

```
MCP server "docs" exposes:  search, get_version
MCP server "deploy" exposes: trigger, status

After connection, agent sees:
  mcp__docs__search
  mcp__docs__get_version
  mcp__deploy__trigger
  mcp__deploy__status
```

MCP is fundamentally a protocol that allows a client to dynamically discover and invoke tools, resources, and prompts exposed by remote servers. Since this is educational code, the `MCPClient` class simplifies real MCP protocol communication, preserving only the core concepts. Its three member functions are defined as follows:

**1. `__init__` — Initialization**

```python
def __init__(self, name: str):
    self.name = name              # Server name, e.g. "docs", "deploy"
    self.tools: list[dict] = []   # Stores tool definitions
    self._handlers: dict[str, callable] = {}  # Stores tool handler functions
```

**2. `register` — Register tools (replaces network discovery)**

```python
def register(self, tool_defs: list[dict], handlers: dict[str, callable]):
    self.tools = tool_defs        # Tool definitions (name, parameters, etc.)
    self._handlers = handlers      # Corresponding handler functions
```

Real MCP: discovers tools via network requests
Simplified version: registers them directly

**3. `call_tool` — Invoke a tool**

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

**Usage example — creating and registering an MCP server:**

1. Create an MCP client

```python
mcp = MCPClient("docs")
```

2. Register tools (simulating server discovery)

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

3. Call a tool

```python
result = mcp.call_tool("search", {"query": "Python"})
print(result)  # "Found results for 'Python'"
```

**Real MCP flow (not implemented in the simplified version):**

```python
class RealMCPClient:
    def discover_tools(self, server_url: str):
        """Discover tools over the network"""
        response = requests.get(f"{server_url}/tools/list")
        return response.json()

    def call_tool(self, tool_name: str, args: dict):
        """Invoke a tool over the network"""
        response = requests.post(
            f"{server_url}/tools/{tool_name}/call",
            json=args
        )
        return response.json()
```

## Design Decisions

- **`mcp__{server}__{tool}` naming convention**: Double underscore delimiter avoids collisions with built-in tools. The prefix makes MCP tools easily identifiable in logs.
- **`normalize_mcp_name()`**: Sanitizes server and tool names to `[a-zA-Z0-9_-]`. Prevents injection via special characters in MCP tool names.
- **Dynamic tool pool assembly**: `assemble_tool_pool()` merges built-in tools with all connected MCP tools before each LLM call. Newly connected servers are immediately available.
- **Mock servers for demonstration**: `docs` and `deploy` are hardcoded mock MCP servers. In a real implementation, these would be live connections to external processes or HTTP endpoints.

## Try these prompts

1. `Connect to the docs MCP server and search for something`
2. `Connect to the deploy server and trigger a deployment`
3. `Connect both servers — what tools are now available?`
