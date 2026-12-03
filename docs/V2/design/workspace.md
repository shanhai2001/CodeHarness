# 工作空间与工具

## 工作空间

工作空间是工具操作的安全边界。

### 核心概念

```python
@dataclass
class Workspace:
    id: str
    root_path: Path        # 授权的根目录
    permission_mode: str   # read-only, workspace-write, trusted
```

### 安全约束

1. **路径限制** - 所有路径必须在 `root_path` 内
2. **符号链接** - 不跟随指向外部的符号链接
3. **版本检查** - 写入前检查预期文件版本

### 路径验证

```python
def validate_path(workspace: Workspace, path: str) -> Path:
    """验证路径安全性"""
    
    # 1. 转换为绝对路径
    full_path = (workspace.root_path / path).resolve()
    
    # 2. 检查是否在工作空间内
    if not str(full_path).startswith(str(workspace.root_path)):
        raise SecurityError(f"路径越界: {path}")
    
    # 3. 检查符号链接
    if full_path.is_symlink():
        target = full_path.readlink()
        if not str(target).startswith(str(workspace.root_path)):
            raise SecurityError(f"符号链接指向外部: {path}")
    
    return full_path
```

## 工具集

### 1. read_file - 读取文件

```python
{
  "name": "read_file",
  "description": "读取文件内容",
  "parameters": {
    "path": {"type": "string", "description": "文件路径（相对于工作目录）"},
    "offset": {"type": "integer", "default": 0, "description": "起始行号（从 0 开始）"},
    "limit": {"type": "integer", "default": 200, "description": "读取行数"}
  }
}
```

**返回**：
```json
{
  "status": "success",
  "content": "文件内容（带行号）",
  "hash": "sha256:...",
  "total_lines": 500,
  "truncated": false
}
```

### 2. list_files - 列出目录

```python
{
  "name": "list_files",
  "parameters": {
    "path": {"type": "string", "default": "."},
    "limit": {"type": "integer", "default": 200}
  }
}
```

**返回**：
```json
{
  "status": "success",
  "content": [
    {"name": "src", "type": "directory"},
    {"name": "README.md", "type": "file", "size": 1024}
  ],
  "truncated": false
}
```

### 3. grep - 搜索内容

```python
{
  "name": "grep",
  "parameters": {
    "query": {"type": "string", "description": "搜索文本（字面匹配）"},
    "path": {"type": "string", "default": "."},
    "limit": {"type": "integer", "default": 100}
  }
}
```

**返回**：
```json
{
  "status": "success",
  "content": [
    {"file": "src/main.py", "line": 42, "text": "匹配的内容"}
  ],
  "truncated": false
}
```

### 4. write_file - 写入文件

```python
{
  "name": "write_file",
  "parameters": {
    "path": {"type": "string"},
    "content": {"type": "string"},
    "expected_hash": {
      "type": ["string", "null"],
      "description": "预期文件哈希（新建时为 null）"
    }
  }
}
```

**行为**：
- `expected_hash = null` → 创建新文件（已存在则失败）
- `expected_hash = "sha256:..."` → 覆盖已有文件（哈希不匹配则失败）

**返回**：
```json
{
  "status": "success",
  "hash": "sha256:..."
}
```

### 5. edit_file - 编辑文件

```python
{
  "name": "edit_file",
  "parameters": {
    "path": {"type": "string"},
    "old_text": {"type": "string", "description": "要替换的文本（必须唯一匹配）"},
    "new_text": {"type": "string"},
    "expected_hash": {"type": "string"}
  }
}
```

**行为**：
1. 验证文件哈希
2. 查找 `old_text`（必须唯一匹配）
3. 替换为 `new_text`
4. 原子写入

**失败情况**：
- 哈希不匹配 → 文件已被修改
- 找不到 `old_text` → 内容不存在
- 多处匹配 → 不唯一，无法确定

### 6. run_shell - 执行命令

```python
{
  "name": "run_shell",
  "parameters": {
    "command": {"type": "string"},
    "cwd": {"type": "string", "default": "."},
    "timeout": {"type": "integer", "default": 120, "description": "超时秒数"}
  }
}
```

**要求**：
- 权限模式为 `trusted`
- 配置中明确启用
- 用户审批（除非预先授权）

**返回**：
```json
{
  "status": "success",
  "exit_code": 0,
  "stdout": "命令输出",
  "stderr": "",
  "truncated": false
}
```

### 7. ask_user - 询问用户

```python
{
  "name": "ask_user",
  "parameters": {
    "kind": {"enum": ["single_choice", "multi_choice", "text", "approval"]},
    "question": {"type": "string"},
    "options": {"type": "array", "items": {"type": "string"}}
  }
}
```

**行为**：
- 触发 LangGraph interrupt
- 等待用户通过 `resume_run()` 提供答案
- 返回用户答案

## 工具注册与执行

### 注册
```python
class ToolRegistry:
    def register(self, tool: Tool) -> None:
        """注册工具"""
        if tool.name in self._tools:
            raise ValueError(f"工具已存在: {tool.name}")
        self._tools[tool.name] = tool
    
    def list_tools(self) -> list[ToolDefinition]:
        """获取所有工具定义（用于传给模型）"""
        return [tool.definition() for tool in self._tools.values()]
```

### 执行流程
```python
class ToolExecutor:
    async def execute(
        self,
        tool_call: ToolCall,
        workspace_id: str
    ) -> ToolResult:
        # 1. 查找工具
        tool = self.registry.get(tool_call.name)
        
        # 2. 验证参数
        validated_args = validate_args(tool.definition(), tool_call.arguments)
        
        # 3. 授权检查
        decision = await self.authorize(tool_call, workspace_id)
        if decision.action == "deny":
            return ToolResult(status="error", error=decision.reason)
        elif decision.action == "ask":
            # 触发用户交互（由 runtime 处理）
            raise NeedApprovalError(decision)
        
        # 4. 记录开始
        await self.record_start(tool_call)
        
        # 5. 执行
        try:
            result = await tool.execute(validated_args, context)
            await self.record_success(tool_call, result)
            return result
        except Exception as e:
            await self.record_failure(tool_call, e)
            raise
```

## 权限策略

```python
class PermissionPolicy:
    async def authorize(
        self,
        tool_call: ToolCall,
        workspace: Workspace
    ) -> AuthzDecision:
        # 1. 检查工具是否允许
        if tool_call.name not in ALLOWED_TOOLS[workspace.permission_mode]:
            return AuthzDecision(action="deny", reason="权限不足")
        
        # 2. 写入工具需要 write 权限
        if tool_call.name in ["write_file", "edit_file"]:
            if workspace.permission_mode == "read-only":
                return AuthzDecision(action="deny", reason="只读模式")
        
        # 3. Shell 命令需要 trusted 权限和明确配置
        if tool_call.name == "run_shell":
            if workspace.permission_mode != "trusted":
                return AuthzDecision(action="deny", reason="需要 trusted 模式")
            
            if not workspace.config.allow_shell:
                return AuthzDecision(action="deny", reason="未启用命令执行")
            
            # 需要用户审批
            if not self.is_preauthorized(tool_call):
                return AuthzDecision(action="ask", reason="需要审批命令")
        
        return AuthzDecision(action="allow", reason="")
```

## 工具结果记录

```sql
CREATE TABLE tool_executions (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    tool_call_id TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    arguments_hash TEXT NOT NULL,
    status TEXT NOT NULL,  -- PREPARED, RUNNING, SUCCEEDED, FAILED, UNKNOWN
    result TEXT,  -- JSON
    error TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    UNIQUE(run_id, tool_call_id)
);
```

**状态转换**：
```
PREPARED → RUNNING → SUCCEEDED/FAILED
                  ↘ UNKNOWN（崩溃）
```

**恢复时使用**：
- `SUCCEEDED` → 复用结果
- `FAILED` → 复用错误
- `RUNNING/UNKNOWN` → 需要人工确认

## 测试要点

1. **路径验证** - 越界路径被拒绝
2. **版本冲突** - 文件被修改后写入失败
3. **权限检查** - 只读模式不能写入
4. **命令授权** - 未授权命令被拒绝或询问用户
5. **唯一匹配** - edit_file 多处匹配时失败
6. **符号链接** - 指向外部的链接被拒绝
