# s16: Team Protocols

## What It Teaches

Structured request-response protocols for team coordination. Teammates can submit plans for approval, and the lead can request shutdown.

## Key Design: Protocol State Machine

```python
@dataclass
class ProtocolState:
    request_id: str
    type: str        # "plan_approval" | "shutdown"
    sender: str
    target: str
    status: str      # "pending" → "approved" | "rejected"
    payload: str
```

Each protocol request creates a `ProtocolState` object that records who sent it, who it's for, its current status, and the accompanying content. Note that the code only supports two protocol types: `shutdown` and `plan_approval`, so `type` only has these two values. Protocol status has 3 states: `pending`, `approved`, `rejected`. `payload` stores the plan content or the reason for shutdown. `request_id` uniquely identifies the protocol request — requests and responses are matched via this `request_id`. A `ProtocolState` is created when a request is sent; when a response is received, the corresponding `ProtocolState` is looked up by `request_id` and its `status` is updated.

**Four-step protocol flow** — using `shutdown_request` as an example, the complete chain:
1. **Lead sends request:**
   ```
   req_id = new_request_id()           # "req_004281"
   pending_requests[req_id] = ProtocolState(type="shutdown", status="pending", ...)
   BUS.send("lead", "alice", "shutdown_request", metadata={"request_id": req_id})
   ```
2. **Teammate receives → dispatch:**
   ```
   inbox = BUS.read_inbox("alice")
   msg_type = msg["type"]              # "shutdown_request"
   → routes to handle_shutdown_request()
   ```
3. **Teammate replies:**
   ```
   BUS.send("alice", "lead", "shutdown_response",
            metadata={"request_id": req_id, "approve": True})
   ```
4. **Lead receives response → match:**
   ```
   match_response("shutdown_response", req_id, approve=True)
   pending_requests[req_id].status = "approved"
   ```
`request_id` is the correlation key throughout the entire chain — the request carries it out and the response brings it back.

**Why protocols are needed:** Without a protocol, when the lead wants a teammate to shut down, it would directly send a message asking the teammate to shut down, and the teammate's unfinished work would be lost. With a protocol, the lead sends a message requesting shutdown; the teammate receives the message, finishes its remaining work first, then sends a reply confirming it has shut down; the lead receives the teammate's message and confirms the teammate has shut down.

```
Teammate                    Lead
  │                            │
  ├── submit_plan(plan)         │
  │   msg_type: plan_approval_request
  │   status: pending
  │                            │
  │                            ├── check_inbox()
  │                            │   → sees plan request
  │                            │
  │                            ├── review_plan(id, approve=True)
  │   ◄── plan_approval_response
  │       status: approved      │
  │                            │
  ├── "[Plan approved]"        │
```

## Design Decisions

- **Request IDs for correlation**: Each protocol exchange gets a unique `req_xxxxxx` ID. Responses reference the request, so the system matches them correctly.
- **Status tracking**: `pending_requests` dictionary tracks all in-flight protocols. Match response by request_id.
- **Blocking wait**: When a teammate submits a plan, it polls its inbox every `IDLE_POLL_INTERVAL` seconds until a response arrives. The teammate can't continue work while waiting.
- **Two protocols, same pattern**: Plan approval and shutdown use the same request-response mechanism. Adding more protocols means adding more types, not new infrastructure.

## Try these prompts

1. `Spawn alice as a backend dev. Ask her to create a file. Then request her shutdown.`
2. `Spawn bob with a refactoring task. Have him submit a plan first. Then review and approve it.`
