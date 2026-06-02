# s02：工具使用

## 教学内容

用多个工具和调度模式扩展智能体。从单个 `bash` 工具演进到完善的工具框架。

## 核心设计：工具调度表

```python
TOOLS = [
    {"name": "bash", ...},
    {"name": "read_file", ...},
    {"name": "write_file", ...},
    {"name": "edit_file", ...},
    {"name": "glob", ...},
]

TOOL_HANDLERS = {
    "bash": run_bash,
    "read_file": run_read,
    "write_file": run_write,
    "edit_file": run_edit,
    "glob": run_glob,
}
```

智能体循环在 `TOOL_HANDLERS` 中查找工具名称并调度执行。此模式可以扩展到任意数量的工具，而无需更改循环逻辑。

注意“output = handler(**block.input)”这一句使用了字典解包语法：

```python
# 示例 1：read_file
block.input = {"path": "config.py", "limit": 50}
handler = run_read

# **block.input 展开为关键字参数
handler(**block.input)
# 等价于：
run_read(path="config.py", limit=50)
```

## 设计决策

- **`safe_path()`**：所有文件操作在访问磁盘之前都通过安全检查来解析路径。防止智能体逃逸工作目录（如 `../../etc/passwd` 攻击）。
- **`edit_file` 使用精确字符串匹配**：智能体提供要替换的精确旧字符串，而非行号。这对 LLM 来说更自然，但要求智能体逐字复现文本。
- **`glob` 用于发现**：智能体可以在读取之前探索文件系统，这对"查找认证逻辑在哪里定义"之类的任务至关重要。

## 尝试如下prompt

1. `Read the file README.md and tell me what this project is about`
2. `Create a file called test.py that prints "hello", then read it back`
3. `Find all Python files in this directory`
4. `Read both README.md and requirements.txt, then create a summary file`
