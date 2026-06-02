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
每个协议请求创建一个ProtocolState对象，记录谁发的、发给谁、当前状态、附带内容。
注意代码只支持两种类型的协议：shutdown和plan_approval，所以type只有这两种。
协议状态有3种：pending, approved, rejected。
payload保存plan的内容或shutdown的原因。
request_id唯一标识该协议请求。request和response会通过这个request_id确认对应关系。
发request时创建ProtocolState，收response时通过 request_id 找到对应ProtocolState，更新其中的status。

四步协议流程
以shutdown_request为例，完整链路：
① Lead 发请求
   req_id = new_request_id()           # "req_004281"
   pending_requests[req_id] = ProtocolState(type="shutdown", status="pending", ...)
   BUS.send("lead", "alice", "shutdown_request", metadata={"request_id": req_id})

② 队友收到 → dispatch
   inbox = BUS.read_inbox("alice")
   msg_type = msg["type"]              # "shutdown_request"
   → 路由到 handle_shutdown_request()

③ 队友回复
   BUS.send("alice", "lead", "shutdown_response",
            metadata={"request_id": req_id, "approve": True})

④ Lead 收响应 → match
   match_response("shutdown_response", req_id, approve=True)
   pending_requests[req_id].status = "approved"
request_id 是贯穿全链路的关联键，请求带着它出去，回复带着它回来。

为什么需要协议：
lead想让teammate shutdown，没有协议时直接发消息要求teammate shutdown，teammate未完成的工作将丢失。
有了协议后，lead发消息要求teammate shutdown，teammate收到消息后，先完成手头剩余的工作，再发回复说明自己
已经shutdown，lead收到teammate的消息，确认teammate已经shutdown。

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
