# 安全模型

## 安全原则

1. **默认拒绝** - 没有明确授权的操作不允许
2. **最小权限** - 默认只读，按需开放写入和命令
3. **明确边界** - 所有操作限制在工作目录内
4. **版本检查** - 写入前检查预期状态
5. **审计记录** - 关键操作有日志

## 权限模式

### read-only（默认）
- ✓ 读取文件
- ✓ 列出目录
- ✓ 搜索内容
- ✗ 写入文件
- ✗ 执行命令

### workspace-write
- ✓ 读取、列出、搜索
- ✓ 写入和编辑文件（需要预期哈希）
- ✗ 执行命令

### trusted
- ✓ 读取、列出、搜索
- ✓ 写入和编辑文件
- ✓ 执行命令（需要明确启用和审批）

## 文件安全

### 路径验证
```python
def validate_path(workspace: Workspace, path: str) -> Path:
    # 1. 规范化路径
    full_path = (workspace.root_path / path).resolve()
    
    # 2. 检查越界
    if not full_path.is_relative_to(workspace.root_path):
        raise SecurityError("路径越界")
    
    # 3. 检查符号链接
    if full_path.is_symlink():
        target = full_path.resolve()
        if not target.is_relative_to(workspace.root_path):
            raise SecurityError("符号链接指向外部")
    
    return full_path
```

### 版本检查
```python
async def write_file(path: str, content: str, expected_hash: str | None):
    # 新建文件
    if expected_hash is None:
        if path.exists():
            raise ConflictError("文件已存在")
        # 创建新文件
        path.write_text(content)
        return
    
    # 覆盖已有文件
    if not path.exists():
        raise NotFoundError("文件不存在")
    
    # 验证哈希
    current_hash = compute_hash(path.read_text())
    if current_hash != expected_hash:
        raise ConflictError("文件已被修改")
    
    # 写入
    path.write_text(content)
```

### 原子写入
```python
async def atomic_write(path: Path, content: str):
    # 1. 写入临时文件
    temp_path = path.parent / f".{path.name}.tmp"
    temp_path.write_text(content)
    
    # 2. 原子替换
    temp_path.replace(path)
```

## 命令安全

### 授权检查
```python
async def authorize_command(command: str, workspace: Workspace) -> AuthzDecision:
    # 1. 检查权限模式
    if workspace.permission_mode != "trusted":
        return AuthzDecision(action="deny", reason="需要 trusted 模式")
    
    # 2. 检查配置
    if not workspace.config.allow_shell:
        return AuthzDecision(action="deny", reason="未启用命令执行")
    
    # 3. 检查是否预授权
    if is_safe_command(command):  # 如 "git status"
        return AuthzDecision(action="allow")
    
    # 4. 需要用户审批
    return AuthzDecision(action="ask", reason="需要审批")
```

### 安全执行
```python
async def execute_command(
    command: str,
    cwd: Path,
    timeout: int = 120
) -> CommandResult:
    # 1. 验证 cwd
    if not cwd.is_relative_to(workspace.root_path):
        raise SecurityError("cwd 越界")
    
    # 2. 限制环境变量
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", ""),
        # 不传递敏感的环境变量
    }
    
    # 3. 执行（带超时和输出限制）
    proc = await asyncio.create_subprocess_shell(
        command,
        cwd=cwd,
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
    )
    
    try:
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(),
            timeout=timeout
        )
        
        # 4. 限制输出大小
        MAX_OUTPUT = 100_000  # 100KB
        if len(stdout) > MAX_OUTPUT:
            stdout = stdout[:MAX_OUTPUT]
            truncated = True
        
        return CommandResult(
            exit_code=proc.returncode,
            stdout=stdout.decode(),
            stderr=stderr.decode(),
            truncated=truncated
        )
    
    except asyncio.TimeoutError:
        proc.kill()
        raise TimeoutError("命令超时")
```

## 敏感信息保护

### 配置文件
```yaml
# 正确：引用环境变量
models:
  default:
    api_key: ${OPENAI_API_KEY}

# 错误：硬编码密钥
models:
  default:
    api_key: sk-xxxxx  # 不要这样做！
```

### 日志脱敏
```python
def sanitize_for_log(data: dict) -> dict:
    """移除敏感信息"""
    sensitive_keys = ["api_key", "token", "password", "secret"]
    
    result = {}
    for key, value in data.items():
        if any(s in key.lower() for s in sensitive_keys):
            result[key] = "***REDACTED***"
        elif isinstance(value, dict):
            result[key] = sanitize_for_log(value)
        else:
            result[key] = value
    
    return result
```

### 事件过滤
```python
def filter_event_data(event: Event) -> Event:
    """过滤事件中的敏感信息"""
    if event.type == "tool.started":
        # 不在事件中包含完整参数
        return Event(
            type=event.type,
            data={
                "tool_name": event.data["tool_name"],
                "tool_call_id": event.data["tool_call_id"],
                # 参数只记录哈希
                "arguments_hash": compute_hash(event.data["arguments"])
            }
        )
    
    return event
```

## 审计日志

### 记录内容
```json
{
  "timestamp": "2024-01-15T10:30:00Z",
  "run_id": "run_123",
  "workspace_id": "ws_456",
  "event": "tool.executed",
  "tool_name": "write_file",
  "arguments_hash": "sha256:...",
  "status": "success",
  "user_approved": false
}
```

### 不记录的内容
- API 密钥
- 完整的工具参数（可能包含敏感数据）
- 文件完整内容
- 命令的完整输出

## 威胁模型

### 防护的威胁
1. **路径穿越** - 通过 `../` 访问工作目录外的文件
2. **符号链接逃逸** - 通过符号链接访问外部文件
3. **并发覆盖** - Agent 覆盖用户的修改
4. **命令注入** - 通过构造的参数执行任意命令
5. **信息泄露** - 敏感信息进入日志或模型

### 不防护的威胁（需要用户意识）
1. **恶意模型** - 假设模型遵循指令，不试图绕过限制
2. **社会工程** - 模型诱导用户授权危险操作
3. **资源耗尽** - 执行大量 token 或长时间运行

## 配置示例

### 安全配置
```yaml
workspace:
  permission_mode: read-only  # 默认只读
  
  # 需要显式启用
  allow_shell: false
  
  # 命令白名单（不需要审批）
  safe_commands:
    - git status
    - git diff
    - npm test
```

### 危险配置（不推荐）
```yaml
workspace:
  permission_mode: trusted
  allow_shell: true
  skip_approval: true  # 危险！跳过所有审批
```

## 安全检查清单

开发时确保：
- [ ] 所有路径操作都经过 `validate_path`
- [ ] 写入操作都检查 `expected_hash`
- [ ] 命令执行需要明确授权
- [ ] 敏感信息不进入日志
- [ ] 事件数据不包含完整参数
- [ ] 有完整的权限测试覆盖

部署时确保：
- [ ] 默认使用 `read-only` 或 `workspace-write` 模式
- [ ] 配置文件权限正确（仅用户可读）
- [ ] API 密钥从环境变量读取
- [ ] 定期审查审计日志
- [ ] 用户理解 `trusted` 模式的风险
