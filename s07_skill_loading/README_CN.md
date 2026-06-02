# s07：技能加载

## 教学内容

双层知识注入系统。技能是包含领域知识或工作流的 markdown 文件。智能体可以低成本查看技能摘要，并按需加载完整内容。

## 核心设计：双层加载

```
第一层（始终存在，成本低）：
  系统提示词中包含：
    - agent-builder：构建和部署 AI 智能体
    - code-review：审查代码质量和安全性
    - ...

第二层（按需，成本高）：
  智能体调用 load_skill("code-review")
    → 完整 SKILL.md 内容作为 tool_result 注入
```

注意：
1、skills目录下是预置的skill。
2、_scan_skills函数在程序开始运行时就被调用执行，扫描skills目录下的所有skill，提取该skill的name，description，raw（完整的SKILL.md的内容），
做为键值，注册到SKILL_REGISTRY[name]中。注意“content”对应完整的SKILL.md的内容（即raw）。这样，程序一运行，就知道有哪些skill可用（name, description），
并且有skill的完整内容（即raw）。
3、build_system函数用于创建系统提示词，它会调用list_skills函数提取SKILL_REGISTRY中的每个skill的name和description（不提取content），注入到系统提示词中，
这就是第一层加载。
4、系统提示词中指示如下需要加载完整的skill信息，LLM可以调用load_skill工具。load_skill工具对应工具函数load_skill会提取SKILL_REGISTRY中的相应skill的content，
注入到消息列表，下一轮LLM对话时就会使用该skill了，这就是第二层加载。


## 设计决策

- **Frontmatter 解析**：技能使用 YAML frontmatter（`---` 块）存储元数据（名称、描述）。解析器在不依赖外部库的情况下提取这些信息。
- **基于文件系统的注册表**：技能存放在 `skills/` 目录中。`scan_skills()` 在启动时读取它们。无需数据库、无需 API——只需文件。
- **第一层是免费的**：技能名称 + 一行描述约消耗 100 tokens。有用的技能可能消耗数千 tokens。双层设计优化了上下文使用。
- **Markdown 作为通用格式**：技能是纯 `.md` 文件。任何人都可以创建技能，无需学习新的 DSL。

## 尝试如下prompt

1. `What skills are available?`
2. `Load the code-review skill and follow its instructions`
3. `I need to do a code review -- load the relevant skill first`
