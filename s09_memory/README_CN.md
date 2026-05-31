# s09：记忆系统

## 教学内容

跨会话的持久记忆。智能体从过去的对话中学习，并在未来的会话中调用相关信息。实现为基于文件的知识库，配有 LLM 驱动的提取管线。

## 核心设计：MEMORY.md 索引

```
会话开始时：
  1. 读取 .memory/MEMORY.md → 注入系统提示词
  2. 读取 .memory/*.md 文件 → 注入已命名的记忆

每轮之后：
  1. LLM 评估："有什么需要记住的吗？"
  2. 如果需要，LLM 生成记忆内容
  3. 写入 .memory/{topic}.md
  4. 更新 MEMORY.md 索引
```

## 设计决策

- **记忆由模型自主选择**：模型自己决定记住什么。系统只会在每次交互后问"你应该保存什么吗？"这避免了系统猜测什么重要。
- **按主题组织的文件，而非按时间顺序的日志**：记忆按主题组织（如 `debugging.md`、`patterns.md`）而非按时间戳。这使得检索更有用。
- **MEMORY.md 作为索引**：单个文件列出所有记忆主题。它始终包含在系统提示词中（最多 2000 字符）。主题文件按需加载。
- **记忆是纯 markdown**：人类可读，可在智能体之外编辑。知识库不是一个黑箱。

## 尝试如下prompt
enter across multiple turns, observe memory accumulation and loading:

1. `I prefer using tabs for indentation, not spaces. Remember that.`
2. `Create a Python file called test.py` (observe whether the Agent uses tabs)
3. `What did I tell you about my preferences?` (observe whether the Agent remembers)
4. `I also prefer single quotes over double quotes for strings.`
