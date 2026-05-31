# s16：团队协议

## 教学内容

用于团队协调的结构化请求-响应协议。队友可以提交计划供审批，主智能体可以请求关闭。

## 核心设计：协议状态机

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
队友                          主智能体
  │                            │
  ├── submit_plan(plan)         │
  │   msg_type: plan_approval_request
  │   status: pending
  │                            │
  │                            ├── check_inbox()
  │                            │   → 看到计划请求
  │                            │
  │                            ├── review_plan(id, approve=True)
  │   ◄── plan_approval_response
  │       status: approved      │
  │                            │
  ├── "[计划已批准]"            │
```

## 设计决策

- **请求 ID 用于关联**：每个协议交换获得唯一的 `req_xxxxxx` ID。响应引用请求，以便系统正确匹配它们。
- **状态追踪**：`pending_requests` 字典跟踪所有进行中的协议。通过 request_id 匹配响应。
- **阻塞等待**：当队友提交计划时，它每 `IDLE_POLL_INTERVAL` 秒轮询一次收件箱，直到收到响应。等待期间队友无法继续工作。
- **两个协议，相同模式**：计划审批和关闭使用相同的请求-响应机制。添加更多协议意味着添加更多类型，而非新的基础设施。

## 尝试如下prompt

1. `Spawn alice as a backend dev. Ask her to create a file. Then request her shutdown.`
2. `Spawn bob with a refactoring task. Have him submit a plan first. Then review and approve it.`
