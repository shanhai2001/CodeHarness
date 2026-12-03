# 核心接口定义

本文档定义各层之间的关键接口，使用 Python Protocol 表示契约。

## 领域对象

```python
@dataclass
class Session:
    """会话：一次持续的对话"""
    id: str
    workspace_id: str
    agent_id: str
    thread_id: str  # LangGraph thread
    title: str
    created_at: datetime

@dataclass
class Run:
    """运行：一次任务执行"""
    id: str
    session_id: str
    status: RunStatus  # CREATED, RUNNING, WAITING_USER, COMPLETED, FAILED, CANCELLED
    created_at: datetime
    updated_at: datetime

@dataclass
class Message:
    """消息：用户或 AI 的一条消息"""
    role: str  # user, assistant, tool
    content: list[ContentBlock]  # text, tool_call, tool_result

@dataclass
class ToolCall:
    """工具调用"""
    id: str
    name: str
    arguments: dict
```

## 1. Agent Service 接口

```python
class AgentService(Protocol):
    """Agent 服务层：管理会话和运行生命周期"""
    
    async def create_session(
        self, 
        workspace_id: str,
        agent_definition_id: str
    ) -> Session:
        """创建新会话"""
        ...
    
    async def start_run(
        self,
        session_id: str,
        user_message: str
    ) -> RunHandle:
        """开始新任务"""
        ...
    
    async def resume_run(
        self,
        run_id: str,
        answer: Answer
    ) -> RunHandle:
        """恢复等待中的任务"""
        ...
    
    def subscribe(
        self,
        run_id: str,
        after_sequence: int = 0
    ) -> AsyncIterator[Event]:
        """订阅运行事件"""
        ...
```

## 2. Agent Runtime 接口

```python
class AgentRuntime(Protocol):
    """Agent 运行时：执行 Agent 循环"""
    
    def execute(
        self,
        request: RunRequest,
        context: ExecutionContext
    ) -> AsyncIterator[Event]:
        """执行新任务，产生事件流"""
        ...
    
    def resume(
        self,
        request: ResumeRequest,
        context: ExecutionContext
    ) -> AsyncIterator[Event]:
        """从检查点恢复执行"""
        ...
```

## 3. Model Provider 接口

```python
class ModelProvider(Protocol):
    """模型提供者：调用 LLM"""
    
    def stream(
        self,
        request: ModelRequest
    ) -> AsyncIterator[ModelEvent]:
        """流式调用模型"""
        ...
    
    def capabilities(self, model_id: str) -> ModelCapabilities:
        """查询模型能力"""
        ...

@dataclass
class ModelRequest:
    model_id: str
    messages: list[Message]
    tools: list[ToolDefinition]
    max_output_tokens: int | None = None

@dataclass
class ModelEvent:
    kind: str  # text_delta, tool_call_delta, usage, completed, error
    content: Any
```

## 4. Tool 接口

```python
class Tool(Protocol):
    """工具：可被 Agent 调用的操作"""
    
    def definition(self) -> ToolDefinition:
        """工具的 JSON schema 定义"""
        ...
    
    async def execute(
        self,
        args: dict,
        context: ToolContext
    ) -> ToolResult:
        """执行工具"""
        ...

@dataclass
class ToolDefinition:
    name: str
    description: str
    parameters: dict  # JSON Schema

@dataclass
class ToolResult:
    status: str  # success, error, unsupported
    content: str
    error: str | None = None
```

## 5. Workspace 接口

```python
class Workspace(Protocol):
    """工作空间：提供文件和命令能力"""
    
    @property
    def id(self) -> str: ...
    
    @property
    def root_path(self) -> Path: ...
    
    async def read_file(
        self,
        path: str,
        offset: int = 0,
        limit: int = 200
    ) -> FileContent:
        """读取文件"""
        ...
    
    async def write_file(
        self,
        path: str,
        content: str,
        expected_hash: str | None
    ) -> FileResult:
        """写入文件（需要预期哈希）"""
        ...
    
    async def edit_file(
        self,
        path: str,
        old_text: str,
        new_text: str,
        expected_hash: str
    ) -> FileResult:
        """精确编辑文件"""
        ...
    
    async def execute_command(
        self,
        command: str,
        cwd: str = ".",
        timeout: int = 120
    ) -> CommandResult:
        """执行命令"""
        ...
```

## 6. Context Builder 接口

```python
class ContextBuilder(Protocol):
    """上下文构建器：准备模型输入"""
    
    async def build(
        self,
        request: ContextRequest
    ) -> ModelRequest:
        """构建模型请求"""
        ...

@dataclass
class ContextRequest:
    session_id: str
    run_id: str
    workspace_id: str
    user_message: str
    history: list[Message]
    tools: list[ToolDefinition]
```

## 7. 持久化接口

```python
class SessionRepository(Protocol):
    """会话存储"""
    
    async def create(self, session: Session) -> None: ...
    async def get(self, session_id: str) -> Session: ...
    async def list(self, workspace_id: str) -> list[Session]: ...

class RunRepository(Protocol):
    """运行状态存储"""
    
    async def create(self, run: Run) -> None: ...
    async def get(self, run_id: str) -> Run: ...
    async def update_status(self, run_id: str, status: RunStatus) -> None: ...

class MessageRepository(Protocol):
    """消息历史存储"""
    
    async def append(self, run_id: str, message: Message) -> None: ...
    async def list(self, session_id: str, limit: int = 100) -> list[Message]: ...
```

## 8. 事件接口

```python
@dataclass
class Event:
    """运行事件"""
    type: str  # run.started, message.delta, tool.started, tool.completed, run.completed, ...
    sequence: int
    run_id: str
    data: dict
    timestamp: datetime

class EventBus(Protocol):
    """事件总线"""
    
    async def publish(self, run_id: str, event: Event) -> None:
        """发布事件"""
        ...
    
    def subscribe(self, run_id: str) -> AsyncIterator[Event]:
        """订阅事件"""
        ...
```

## 权限与授权

```python
class PermissionPolicy(Protocol):
    """权限策略"""
    
    async def authorize(
        self,
        tool_call: ToolCall,
        workspace: Workspace
    ) -> AuthzDecision:
        """授权工具调用"""
        ...

@dataclass
class AuthzDecision:
    action: str  # allow, deny, ask
    reason: str
```

## 接口使用示例

### 完整流程
```python
# 1. 创建会话
session = await agent_service.create_session(
    workspace_id="ws_123",
    agent_definition_id="default"
)

# 2. 开始运行
run_handle = await agent_service.start_run(
    session_id=session.id,
    user_message="修复 bug"
)

# 3. 订阅事件
async for event in agent_service.subscribe(run_handle.run_id):
    if event.type == "message.delta":
        print(event.data["text"], end="")
    elif event.type == "tool.started":
        print(f"\n执行: {event.data['name']}")
    elif event.type == "run.waiting_user":
        # 需要用户输入
        answer = input("请回答: ")
        await agent_service.resume_run(run_handle.run_id, answer)
```

## 设计原则

1. **面向接口** - 使用 Protocol 定义契约，实现可替换
2. **异步优先** - 所有 I/O 操作都是异步的
3. **类型安全** - 使用 dataclass 和类型注解
4. **简单数据** - 接口传递简单的数据对象，不传递复杂依赖
5. **明确错误** - 失败通过异常或明确的错误状态返回
