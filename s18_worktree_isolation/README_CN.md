# s18：工作树隔离

## 教学内容

使用 `git worktree` 为每个任务提供隔离的文件系统工作空间。多个智能体可以在不产生文件冲突的情况下处理不同的任务。

## 核心设计：Git Worktree 管理

```
主工作树：~/project/
工作树：  ~/project/.worktrees/{name}/

  任务："fix-login"  → 工作树 "fix-login"  （分支：wt/fix-login）
  任务："add-api"    → 工作树 "add-api"    （分支：wt/add-api）
  任务："refactor"   → 工作树 "refactor"   （分支：wt/refactor）
```

增加一个工具create_worktree，LLM创建任务时会调用create_worktree工具通过git worktree命令，创建worktree。
同时将task与worktree绑定，即将wroktree的名字赋值给Task.worktree字段。
spawn_teammate_thread函数中，teammate agent的线程函数run()中，定义了wt_ctx字典，用于保存teammate的worktree路径。
teammate认领带worktree的任务时，teammate的将task的worktree路径保存到wt_ctx中；teammate agent的所有工具都将在worktree下执行。
这样就达到了不同agent之间互相隔离的目的。

## 设计决策

- **任务-工作树绑定**：`Task.worktree` 字段将任务链接到其工作树。当队友认领任务时，它会切换到那个目录。
- **名称验证**：`validate_worktree_name()` 强制 `^[A-Za-z0-9._-]{1,64}$`。防止通过工作树名称进行路径穿越和其他注入攻击。
- **带未提交更改检查的安全删除**：`remove_worktree()` 如果有未提交文件或未推送的提交，则拒绝删除。使用 `discard_changes=true` 强制删除。
- **事件日志**：所有工作树操作（创建、删除、保留）记录到 `.worktrees/events.jsonl` 用于审计追踪。
- **分支命名规范**：工作树使用分支前缀 `wt/{name}` 以避免与 feature 分支冲突。

## 尝试如下prompt

`Create two tasks, then create worktrees for each (bind with task_id). Spawn alice and bob. Watch them auto-claim and work in isolated directories.`
