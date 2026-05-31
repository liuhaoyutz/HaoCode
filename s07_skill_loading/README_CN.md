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

## 设计决策

- **Frontmatter 解析**：技能使用 YAML frontmatter（`---` 块）存储元数据（名称、描述）。解析器在不依赖外部库的情况下提取这些信息。
- **基于文件系统的注册表**：技能存放在 `skills/` 目录中。`scan_skills()` 在启动时读取它们。无需数据库、无需 API——只需文件。
- **第一层是免费的**：技能名称 + 一行描述约消耗 100 tokens。有用的技能可能消耗数千 tokens。双层设计优化了上下文使用。
- **Markdown 作为通用格式**：技能是纯 `.md` 文件。任何人都可以创建技能，无需学习新的 DSL。

## 尝试如下prompt

1. `What skills are available?`
2. `Load the code-review skill and follow its instructions`
3. `I need to do a code review -- load the relevant skill first`
