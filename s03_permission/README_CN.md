# s03：权限系统

## 教学内容

在每次工具执行前插入三道门权限检查。这是信任的 AI 与真实系统之间的边界。

## 核心设计：三道门

```
工具调用到达
     │
     ▼
第一道门：硬拒绝列表
│  rm -rf /, sudo, shutdown, mkfs, dd if=
│  → 立即阻止，不可申诉
     │ （不在拒绝列表中）
     ▼
第二道门：基于规则的检查
│  写入工作区外？ → 阻止
│  危险命令？ → 标记给用户
     │
     ▼
第三道门：用户审批（针对破坏性操作）
│  打印命令，询问 y/N
│  → 用户决定
     │ （已批准）
     ▼
执行工具
```

具体来看一下第二道门，PERMISSION_RULES定义了如下规则：
对于write_file和edit_file两个工具，如果参数指定的要编辑的文件位于工作目录之外，则返回“Writing outside workspace”。
对于bash工具，如果命令包含“rm ”，“> /etc”，“chmod 777”这3种字符串，则返回“Potentially destructive command”。
对于bash工具，如果命令包含"curl", "wget", "pip install", "npm install"这4种字符串，则返回“Downloading or installing packages”。
对于write_file和edit_file两个工具，如果参数指定的要编辑的文件名以".pyc", ".exe", ".bin", ".so"结尾，则返回"Writing binary or compiled file"。
如果LLM要求执行的工具符合上面四种情况之一，就会触发第三道门，要求用户确认是否执行。

## 设计决策

- **按成本排序的门控**：第一道门（零成本）最先执行，第三道门（用户交互，成本高昂）最后执行。
- **`safe_path()` 现已成为强制性门槛**：每个文件写入/编辑都须经过它。不信任任何工具处理器自行做验证。
- **用户审批是交互式的**：智能体暂停并等待终端输入。这是有意为之——破坏性操作永远不应完全自动化。
- **拒绝列表与危险列表分离**：`rm -rf /` 始终被阻止。`rm some_file.txt` 只需用户审批一次。

## 尝试如下prompt

1. `Create a file called test.txt in the current directory` (should pass through)
2. `Delete all temporary files in /tmp` (bash + rm triggers Gate 2)
3. `What files are in the current directory?` (read-only, all pass)
4. `Try to write a file to /etc/something` (writing outside workspace triggers Gate 2)
