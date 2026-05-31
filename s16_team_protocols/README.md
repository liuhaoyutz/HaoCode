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
