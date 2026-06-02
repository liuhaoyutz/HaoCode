# s17：自主智能体

## 教学内容

自管理工作生命周期的智能体。空闲时，它们轮询新任务和消息。这使得"一劳永逸"的团队模型成为可能——主智能体分配任务，队友自行决定做什么。

## 核心设计：WORK/IDLE 生命周期

```
     ┌──────────────────────────────────┐
     │                                  │
     ▼                                  │
  ┌──────┐    有收件箱/任务    ┌────┐  │
  │ IDLE │─────────────────────▶│WORK│  │
  └──────┘                      └────┘  │
     │                             │    │
     │ 超时（60 秒）              │ 完成（没有更多工作）
     ▼                             │    │
  ┌──────────┐                     │    │
  │ SHUTDOWN │                     │    │
  └──────────┘                     └────┘
                                     │
                                     └──── （再次空闲轮询）
```

spawn_teammate_thread函数创建teammate子线程，线程函数run()中的teammate主循环分为2个部分，一是work，二是idle。
work部分首先读取收件箱，处理其他agent发给自己的消息，调用LLM和工具。
work部分执行完毕后，就会执行idle部分，调用idle_poll函数，该函数首先查看收件箱，如果有要处理的消息，将消息注入messages列表，返回work部分执行。
如果没有要处理的消息，idle_poll函数会调用scan_unclaimed_tasks，查看有没有未分配的任务，如果有任务，将任务注入messages列表，返回work部分执行。
如果idle_pool空等待60秒，没有任务可执行，就结束teammate agent。

## 设计决策

- **`scan_unclaimed_tasks()`**：查找待处理、无人认领且依赖已满足的任务。队友自动认领找到的第一个任务。
- **身份重新注入**：上下文压缩后，队友的身份消息被重新插入。没有这一点，智能体在压缩后会忘记自己是谁。
- **轮询，而非推送**：队友每 `IDLE_POLL_INTERVAL`（5 秒）检查一次收件箱消息和无人认领的任务。这避免了通知系统的复杂性。
- **Worktree 自动切换**：当队友认领一个绑定到 worktree 的任务时，它的 `cwd` 自动切换到该 worktree。

## 尝试如下prompt

`Create 3 tasks on the board, then spawn alice and bob. Watch them auto-claim and work.`
