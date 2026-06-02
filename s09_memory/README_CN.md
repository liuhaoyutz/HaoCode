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

注意：
1、每个记忆对应.memory目录下的一个.md 文件，带YAML frontmatter（name / description / type）。
2、.memory/MEMORY.md文件是对所有记忆文件的索引，一行一个链接，注入 SYSTEM。
3、write_memory_file函数用于创建一个记忆文件，创建完会调用_rebuild_index函数更新MEMORY.md。
4、_rebuild_index函数读取.memory目录下的所有记忆文件，重新创建MEMORY.md。
5、主循环中，每一轮调用LLM前：
（1）先调用build_system重新创建系统提示词，其中会调用read_memory_index读取MEMORY.md，注入系统提示词。
（2）然后调用load_memories，其中会调用select_relevant_memories，根据最近3条user消息，用LLM从所有记忆文件中选择最相关的记忆文件，再用read_memory_file读取记忆文件内容，注入系统提示词。
6、主循环中，整个会话结束后（整个会话可能包括多轮LLM调用，只有最后一轮结束后才执行下面的调用）：
（1）调用extract_memories函数，使用LLM从最近对话中提取新的用户偏好、约束或项目事实，进而调用write_memory_file持久化为相应记忆文件，并更新MEMORY.md。
（2）调用consolidate_memories函数，如果记忆文件数量达到阈值（10个）时，使用LLM自动合并重复记忆、删除过时记忆、保持记忆库精简有效（这个过程是先删除所有旧的，再创建新的记忆文件）。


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
