# 数据持久化

## 存储架构

使用两个独立的 SQLite 数据库：

```
~/.codeharness/workspaces/<workspace_id>/
├── app.db          # 应用数据（业务逻辑）
└── checkpoints.db  # LangGraph 状态
```

**分离原因**：
- `app.db` - 应用层查询和管理（会话、运行、消息、工具记录）
- `checkpoints.db` - LangGraph 框架管理（状态恢复）
- 两者没有原子事务保证，通过 ID 对账

## 应用数据库 Schema

### workspaces
```sql
CREATE TABLE workspaces (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    root_path TEXT NOT NULL UNIQUE,
    permission_mode TEXT NOT NULL,  -- read-only, workspace-write, trusted
    created_at TEXT NOT NULL,
    archived_at TEXT
);
```

### sessions
```sql
CREATE TABLE sessions (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    thread_id TEXT NOT NULL UNIQUE,  -- LangGraph thread
    title TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    archived_at TEXT,
    FOREIGN KEY (workspace_id) REFERENCES workspaces(id)
);

CREATE INDEX idx_sessions_workspace ON sessions(workspace_id, updated_at DESC);
```

### runs
```sql
CREATE TABLE runs (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    status TEXT NOT NULL,  -- CREATED, RUNNING, WAITING_USER, COMPLETED, FAILED, CANCELLED
    user_message TEXT,
    result TEXT,
    error TEXT,
    usage_total_tokens INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id)
);

CREATE INDEX idx_runs_session ON runs(session_id, created_at DESC);
CREATE INDEX idx_runs_status ON runs(status) WHERE status IN ('RUNNING', 'WAITING_USER');
```

### messages
```sql
CREATE TABLE messages (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    ordinal INTEGER NOT NULL,  -- 消息顺序
    role TEXT NOT NULL,        -- user, assistant, tool
    content TEXT NOT NULL,     -- JSON: list[ContentBlock]
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES runs(id),
    UNIQUE(run_id, ordinal)
);

CREATE INDEX idx_messages_run ON messages(run_id, ordinal);
```

### tool_executions
```sql
CREATE TABLE tool_executions (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    tool_call_id TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    arguments_hash TEXT NOT NULL,
    status TEXT NOT NULL,  -- PREPARED, RUNNING, SUCCEEDED, FAILED, UNKNOWN
    result TEXT,           -- JSON
    error TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    FOREIGN KEY (run_id) REFERENCES runs(id),
    UNIQUE(run_id, tool_call_id)
);

CREATE INDEX idx_tool_executions_run ON tool_executions(run_id, created_at);
CREATE INDEX idx_tool_executions_status ON tool_executions(status) 
    WHERE status IN ('RUNNING', 'UNKNOWN');
```

### interactions
```sql
CREATE TABLE interactions (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    kind TEXT NOT NULL,        -- single_choice, multi_choice, text, approval
    question TEXT NOT NULL,
    options TEXT,              -- JSON array
    answer TEXT,
    status TEXT NOT NULL,      -- PENDING, ANSWERED
    created_at TEXT NOT NULL,
    answered_at TEXT,
    FOREIGN KEY (run_id) REFERENCES runs(id)
);

CREATE INDEX idx_interactions_run_pending ON interactions(run_id) 
    WHERE status = 'PENDING';
```

### events
```sql
CREATE TABLE events (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    type TEXT NOT NULL,
    data TEXT NOT NULL,  -- JSON
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES runs(id),
    UNIQUE(run_id, sequence)
);

CREATE INDEX idx_events_run ON events(run_id, sequence);
```

## 数据访问层

使用 Repository 模式封装数据访问。

### SessionRepository
```python
class SessionRepository:
    async def create(self, session: Session) -> None:
        """创建会话"""
        ...
    
    async def get(self, session_id: str) -> Session:
        """获取会话"""
        ...
    
    async def list(self, workspace_id: str, limit: int = 100) -> list[Session]:
        """列出会话（按更新时间倒序）"""
        ...
    
    async def update_timestamp(self, session_id: str) -> None:
        """更新会话时间戳"""
        ...
```

### RunRepository
```python
class RunRepository:
    async def create(self, run: Run) -> None:
        """创建运行"""
        ...
    
    async def get(self, run_id: str) -> Run:
        """获取运行"""
        ...
    
    async def update_status(
        self, 
        run_id: str, 
        status: RunStatus,
        error: str | None = None
    ) -> None:
        """更新运行状态"""
        ...
    
    async def get_active_run(self, session_id: str) -> Run | None:
        """获取会话的活跃运行"""
        ...
```

### MessageRepository
```python
class MessageRepository:
    async def append(self, run_id: str, message: Message) -> None:
        """追加消息"""
        ...
    
    async def list(
        self, 
        session_id: str, 
        limit: int = 100
    ) -> list[Message]:
        """获取消息历史"""
        ...
```

### ToolExecutionRepository
```python
class ToolExecutionRepository:
    async def prepare(self, execution: ToolExecution) -> None:
        """记录准备执行"""
        ...
    
    async def mark_running(self, execution_id: str) -> None:
        """标记为运行中"""
        ...
    
    async def complete(
        self, 
        execution_id: str, 
        result: ToolResult
    ) -> None:
        """记录完成"""
        ...
    
    async def get(self, run_id: str, tool_call_id: str) -> ToolExecution | None:
        """获取执行记录"""
        ...
```

## 事务管理

### 单操作事务
```python
async def create_session(self, session: Session) -> None:
    async with self.db.begin():
        await self.db.execute(
            "INSERT INTO sessions (...) VALUES (...)",
            session_to_params(session)
        )
```

### 多操作事务
```python
async def finalize_run(self, run_id: str, final_message: Message) -> None:
    async with self.db.begin():
        # 1. 追加最终消息
        await self.messages.append(run_id, final_message)
        
        # 2. 更新运行状态
        await self.runs.update_status(run_id, RunStatus.COMPLETED)
        
        # 3. 发布事件
        await self.events.append(run_id, Event(type="run.completed", ...))
```

## 检查点与应用数据的一致性

### 问题
两个数据库没有原子事务保证，可能不一致：
- Checkpoint 保存了，应用数据没保存 → 恢复后状态丢失
- 应用数据保存了，checkpoint 没保存 → 恢复后重复执行

### 解决方案

**设计原则**：通过 ID 对账，检测不一致时停止恢复。

```python
async def validate_recovery(run_id: str, thread_id: str) -> bool:
    # 1. 获取 checkpoint 状态
    checkpoint = await checkpointer.get_latest(thread_id)
    if not checkpoint:
        return False
    
    # 2. 获取应用运行状态
    run = await run_repo.get(run_id)
    
    # 3. 获取工具执行记录
    tool_executions = await tool_repo.list(run_id)
    
    # 4. 对账
    checkpoint_tool_ids = extract_tool_ids_from_checkpoint(checkpoint)
    db_tool_ids = [ex.tool_call_id for ex in tool_executions]
    
    # Checkpoint 中的工具必须都在数据库中
    if not set(checkpoint_tool_ids).issubset(set(db_tool_ids)):
        logger.error("Checkpoint 和数据库不一致")
        return False
    
    # 检查状态
    for tool_id in checkpoint_tool_ids:
        execution = next(ex for ex in tool_executions if ex.tool_call_id == tool_id)
        if execution.status not in ["SUCCEEDED", "FAILED"]:
            logger.error(f"工具 {tool_id} 状态异常: {execution.status}")
            return False
    
    return True
```

## 恢复策略

### 场景 1：正常等待用户
```
Checkpoint: 在 interrupt 节点
Run 状态: WAITING_USER
Interaction: PENDING

→ 可以安全恢复
```

### 场景 2：崩溃在工具执行中
```
Checkpoint: 在 tool 节点
Run 状态: RUNNING
Tool 状态: RUNNING

→ 不能自动恢复，需要人工确认外部副作用
```

### 场景 3：崩溃在模型调用中
```
Checkpoint: 在 model 节点
Run 状态: RUNNING
Tool 状态: 全部 SUCCEEDED/FAILED

→ 可以恢复（重新调用模型）
```

## 数据清理

### 归档会话
```python
async def archive_session(session_id: str) -> None:
    async with db.begin():
        # 标记归档，不删除数据
        await db.execute(
            "UPDATE sessions SET archived_at = ? WHERE id = ?",
            (datetime.now(), session_id)
        )
```

### 删除会话（慎用）
```python
async def delete_session(session_id: str) -> None:
    async with db.begin():
        # 1. 删除消息
        await db.execute("DELETE FROM messages WHERE run_id IN (SELECT id FROM runs WHERE session_id = ?)", (session_id,))
        
        # 2. 删除工具记录
        await db.execute("DELETE FROM tool_executions WHERE run_id IN (SELECT id FROM runs WHERE session_id = ?)", (session_id,))
        
        # 3. 删除运行
        await db.execute("DELETE FROM runs WHERE session_id = ?", (session_id,))
        
        # 4. 删除会话
        await db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        
        # 5. 清理 checkpoint（需要 thread_id）
        await checkpointer.delete_thread(thread_id)
```

## 数据库配置

```python
# 连接设置
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;  # 平衡性能和安全
PRAGMA busy_timeout = 5000;
```

## 迁移管理

使用 Alembic 管理 schema 变更。

```bash
# 创建迁移
alembic revision -m "add_xxx_table"

# 执行迁移
alembic upgrade head

# 回滚
alembic downgrade -1
```

## 备份

```python
async def backup_workspace(workspace_id: str, backup_dir: Path) -> None:
    """备份工作空间数据"""
    workspace_dir = get_workspace_dir(workspace_id)
    
    # 1. 备份 app.db
    async with aiosqlite.connect(workspace_dir / "app.db") as db:
        await db.execute("VACUUM INTO ?", (str(backup_dir / "app.db"),))
    
    # 2. 备份 checkpoints.db
    async with aiosqlite.connect(workspace_dir / "checkpoints.db") as db:
        await db.execute("VACUUM INTO ?", (str(backup_dir / "checkpoints.db"),))
    
    # 3. 记录备份元数据
    metadata = {
        "workspace_id": workspace_id,
        "timestamp": datetime.now().isoformat(),
        "version": get_app_version()
    }
    (backup_dir / "metadata.json").write_text(json.dumps(metadata))
```

## 测试要点

1. **事务原子性** - 多操作要么全成功，要么全失败
2. **并发安全** - 同一会话不能有多个活跃 run
3. **外键约束** - 删除会话时级联删除相关数据
4. **恢复一致性** - Checkpoint 和数据库状态对账
5. **迁移兼容** - 旧版本数据能升级到新版本
