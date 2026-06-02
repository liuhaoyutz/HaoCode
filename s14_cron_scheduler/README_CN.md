# s14：Cron 调度器

## 教学内容

使用 cron 表达式执行定时任务。智能体可以注册在指定时间触发的重复或一次性任务。

## 核心设计：Cron 引擎

```python
@dataclass
class CronJob:
    id: str
    cron: str      # "*/5 * * * *"（标准 5 字段）
    prompt: str    # 触发时注入的内容
    recurring: bool
    durable: bool  # 重启后是否存活？
```

- **Cron 表达式解析器**：完整的 5 字段解析器，支持 `*`、`*/N`、`,`、`-` 和精确值。无需外部库依赖。
- **持久化任务**：保存到 `.scheduled_tasks.json` 并在启动时重新加载。会话级任务仅存在于内存中。
- **每分钟匹配**：调度线程每秒检查所有任务，以当前分钟标记为基准，避免重复触发。
- **一次性任务自动删除**：非重复任务在触发后从调度表中移除。

定时任务会保存到.scheduled_tasks.json文件中。
每次程序启动时：
（1）先调用load_durable_jobs从.scheduled_tasks.json文件中读取已经设置的定时任务，保存到scheduled_jobs字典中。
（2）再调用threading.Thread(target=cron_scheduler_loop, daemon=True).start()启动调度器线程，每秒检查一次，时间到了把任务塞进cron_queue列表。
再由 queue processor 在 Agent 空闲时自动交付。
（3）再调用threading.Thread(target=queue_processor_loop, daemon=True).start()启动处理线程，每0.2秒检查一次cron_queue中有没有定时任务需要执行，
如果有，调用run_agent_turn_locked进而调用agent_loop执行该定时任务。

## 设计决策

- **自定义解析器而非库依赖**：从零编写 cron 解析器使项目保持无依赖，并具有教育意义。
- **基于标记的触发**：`_last_fired[job_id] = minute_marker` 防止在同一分钟内多次触发。
- **Cron 自动运行**：一个后台线程监控 cron 队列，将触发的任务自动送入智能体循环，即使在空闲期间也是如此。

## 尝试如下prompt

1. `Schedule a task to print the current date every 2 minutes`
2. `List all cron jobs`
3. `Create a one-shot reminder in 1 minute to check the build status`
4. `Cancel the recurring job and verify with list_crons`
