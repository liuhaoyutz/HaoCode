# s15: Agent Teams

## What It Teaches

Multi-agent collaboration through a MessageBus. The lead agent spawns teammates in background threads and communicates via file-based mailboxes.

## Key Design: MessageBus

```python
class MessageBus:
    def send(from, to, content, msg_type, metadata):
        # Append JSON line to .mailboxes/{to}.jsonl

    def read_inbox(agent):
        # Read and delete .mailboxes/{agent}.jsonl
```

```
Lead Agent                  Teammate (thread)
    │                            │
    ├── spawn_teammate() ────────┤ (starts agent loop)
    │                            │
    ├── send_message(to="bob") ──┤ (appears in bob's inbox)
    │                            │
    │   ◄──── send_message(to="lead") ──┤
    │   (check_inbox)            │
    │                            │
    ├── request_shutdown ────────┤ (protocol message)
    │                            │
    │   ◄──── result ────────────┤ (final summary)
```

Each agent's inbox is a JSONL file — every agent has its own dedicated `.jsonl` file. `MessageBus` is a class with two functions: `send` writes a message to a specified agent's inbox, and `read_inbox` reads from the agent's own inbox. `spawn_teammate_thread` creates a separate thread for each teammate agent, each with its own independent prompt, tool list, and message list. When a teammate agent finishes executing, it sends its final message back to the lead agent.

## Design Decisions

- **File-based mailboxes**: `.mailboxes/{agent_name}.jsonl` — simple, persistent, debuggable. No message queue infrastructure needed.
- **Consume-on-read**: `read_inbox()` reads then deletes the file. Messages are delivered exactly once.
- **Teammates run in daemon threads**: When the main process exits, all teammates exit automatically.
- **Each teammate has its own agent loop**: Not a shared loop with multiplexing. This means each teammate independently calls the LLM API.

## Try these prompts

1. `Spawn alice as a backend developer. Ask her to create a file called schema.sql with a users table.`
2. `Check your inbox for alice's result.`
3. `Spawn bob as a tester. Ask him to check if schema.sql exists and list its contents.`
