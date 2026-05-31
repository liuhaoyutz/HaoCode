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

## Design Decisions

- **`mcp__{server}__{tool}` naming convention**: Double underscore delimiter avoids collisions with built-in tools. The prefix makes MCP tools easily identifiable in logs.
- **`normalize_mcp_name()`**: Sanitizes server and tool names to `[a-zA-Z0-9_-]`. Prevents injection via special characters in MCP tool names.
- **Dynamic tool pool assembly**: `assemble_tool_pool()` merges built-in tools with all connected MCP tools before each LLM call. Newly connected servers are immediately available.
- **Mock servers for demonstration**: `docs` and `deploy` are hardcoded mock MCP servers. In a real implementation, these would be live connections to external processes or HTTP endpoints.

## Try these prompts

1. `Connect to the docs MCP server and search for something`
2. `Connect to the deploy server and trigger a deployment`
3. `Connect both servers — what tools are now available?`
