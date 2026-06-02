# s15：智能体团队

## 教学内容

通过 MessageBus 进行多智能体协作。主智能体在后台线程中生成队友智能体，并通过基于文件的邮箱进行通信。

## 核心设计：MessageBus

```python
class MessageBus:
    def send(from, to, content, msg_type, metadata):
        # 向 .mailboxes/{to}.jsonl 追加 JSON 行

    def read_inbox(agent):
        # 读取并删除 .mailboxes/{agent}.jsonl
```

```
主智能体                    队友（线程）
    │                            │
    ├── spawn_teammate() ────────┤ （启动智能体循环）
    │                            │
    ├── send_message(to="bob") ──┤ （出现在 bob 的收件箱中）
    │                            │
    │   ◄──── send_message(to="lead") ──┤
    │   （check_inbox）           │
    │                            │
    ├── request_shutdown ────────┤ （协议消息）
    │                            │
    │   ◄──── result ────────────┤ （最终摘要）
```

收件箱是一个jsonl文件，每个Agent有独立的收件箱，即每个Agent对应一个自己的jsonl文件。
MessageBus是一个类，包含send和read_inbox两个函数，分别用于将消息写到指定Agent的收件箱，读取自己的收件箱。
spawn_teammate_thread为每个teammate agent创建一个单独的线程运行，具有独立的提示词，工具列表和消息列表。
teammate agent执行完毕后，将最后一条消息发给lead agent。

## 设计决策

- **基于文件的邮箱**：`.mailboxes/{agent_name}.jsonl`——简单、持久、可调试。无需消息队列基础设施。
- **读取即消费**：`read_inbox()` 先读取再删除文件。消息精确投递一次。
- **队友运行在守护线程中**：当主进程退出时，所有队友自动退出。
- **每个队友有自己的智能体循环**：不是带多路复用的共享循环。这意味着每个队友独立调用 LLM API。

## 尝试如下prompt

1. `Spawn alice as a backend developer. Ask her to create a file called schema.sql with a users table.`
2. `Check your inbox for alice's result.`
3. `Spawn bob as a tester. Ask him to check if schema.sql exists and list its contents.`
