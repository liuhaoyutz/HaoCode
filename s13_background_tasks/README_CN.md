# s13：后台任务

## 教学内容

异步运行慢操作而不阻塞智能体循环。构建、测试和安装操作在后台线程中运行，智能体可以继续工作。

## 核心设计：后台执行

```
智能体循环
  │
  ├── 应该在后台运行吗？
  │     ├── run_in_background=true → 是
  │     └── 匹配慢关键词（install, build, test, deploy）→ 是
  │
  ├── 启动后台线程
  │     └── Worker：执行命令，保存结果
  │
  ├── 返回占位符："[Background task bg_0001 started]"
  │
  └── （下一轮）
        │
        ├── collect_background_results()
        │     └── 注入："<task_notification> bg_0001 完成：...</task_notification>"
        │
        ▼
      智能体看到通知，继续工作
```

1、每一轮循环在执行工具调用前，都调用should_run_background函数判断一个task是否应该放在后台执行：
（1）如果run_in_background为true，说明LLM显式要求task在后台执行。
（2）如果bash命令包含"install", "build", "test", "deploy", "compile",
        "docker build", "pip install", "npm install",
        "cargo build", "pytest", "make"
    就将task放在后台执行。
2、如果判断一个task应该放在后台执行后，就会调用start_background_task，用threading.Thread(target=worker, daemon=True)创建守护线程，
并在守护线程函数worker中执行task。
3、每一轮循环都调用collect_background_results收集所有已完成的后台任务结果，将background notifications + tool results注入到消息队列中。

## 设计决策

- **自动检测，而非仅手动选择**：慢关键词（`install`、`build`、`test`、`deploy`、`compile`、`docker build`、`pip install` 等）自动触发后台执行。智能体并不总是知道需要这样做。
- **线程安全的结果收集**：`background_lock` 保护共享的 `background_tasks` 和 `background_results` 字典。
- **结果以结构化通知形式送达**：`<task_notification>` XML 块包含 task_id、状态和摘要。模型可以可靠地解析这些信息。
- **后台任务不中断当前工作**：结果等待到下一轮消息构建时才出现。智能体永远不会收到中途通知。

## 尝试如下prompt

1. `Run pip list in the background and find all Python files in this directory`
2. `Run npm install (use run_in_background) and while waiting, read package.json`
3. `Create a task to setup the project, then run pip list in the background`
