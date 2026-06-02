# s12：任务系统

## 教学内容

具有依赖关系的结构化任务管理系统。任务经历生命周期（pending → in_progress → completed），系统强制执行依赖排序。

## 核心设计：任务数据模型

```python
@dataclass
class Task:
    id: str           # task_<timestamp>_<random>
    subject: str
    description: str
    status: str       # pending | in_progress | completed
    owner: str | None
    blockedBy: list[str]  # 必须先完成的任务 ID 列表
```

核心循环没有跟task直接相关的内容，但是，当用户输入的问题中包含task相关内容时（例如：“创建一个任务，该任务用于访问数据库”），会触发task工具的调用。
run_create_task函数会调用create_task，创建一个task，并调用save_task将该task的信息写到对应的json文件中。
claim_task将待处理的任务分配给 owner，并标记为“in_progress”状态。只有 pending 状态的任务才能被认领，已认领或已完成的任务不能重复认领。如果task有任何依赖未完成，不能认领。
complete_task函数将一个进行中的任务标记为已完成，并自动解锁依赖该任务的下游任务。

## 设计决策

- **基于文件的持久化**：每个任务是一个 `.tasks/task_xxx.json` 文件。不依赖数据库。任务可跨重启持久保存。
- **`can_start()` 检查依赖关系**：只有当 `blockedBy` 中所有任务的 `status == "completed"` 时，任务才能被认领。
- **完成时自动解除阻塞**：当任务完成时，系统扫描刚变为就绪状态的任务并报告。这提供了即时反馈。
- **所有权防止冲突**：一次只能有一个智能体认领任务。认领后，其他智能体看到它是 `in_progress` 状态并跳过。
- **ID 包含时间戳**：`task_<unix_ts>_<random>`——可按创建时间排序，抗碰撞。

## 尝试如下prompt

1. `Create tasks: setup database schema, create API endpoints (depends on schema), write tests (depends on endpoints), write docs (depends on schema)`
2. `List all tasks and their statuses`
3. `Claim the first unblocked task and complete it`
4. `List tasks again — which ones are now unblocked?`
