# 接口契约（设计草案）

以下 Python 片段描述签名和语义，非完整可运行 SDK。实现前需补齐类型与契约测试。

## 领域对象

| 对象 | 关键字段与约束 |
|---|---|
| AgentDefinition | definition_id, revision, model_config_ref, instructions, tool_allowlist, policy_ref, limits |
| AgentInstance | agent_id, definition_revision；V0.1 可用轻量运行标识 |
| Workspace | workspace_id, root, capabilities, backend_type |
| Session | session_id, thread_id, workspace_id, agent_id；V0.1 一对一 thread |
| Run | run_id, session_id, status, config_revision, created_at, updated_at |
| Task | task_id, parent_task_id, goal, acceptance, dependencies（远期；不建空表） |
| Interaction | interaction_id, run_id, kind, schema, status, answer |
| ToolExecution | execution_id, run_id, tool_call_id, argument_hash, status, result_ref |

Run 是一次用户发起的执行；恢复等待中的 run 沿用 run_id；新的用户任务产生新 run。V0.1 同一 session 同时最多一个活跃 run；跨进程用持久化租约或锁，不能仅依赖 asyncio.Lock。不同 run 的标识不可复用。

## Service 与 Runtime

```python
class AgentService(Protocol):
    async def create_session(self, request: SessionRequest) -> Session: ...
    async def start_run(self, request: RunRequest) -> RunHandle: ...
    async def resume_run(self, request: ResumeRequest) -> RunHandle: ...
    async def cancel_run(self, run_id: str) -> None: ...
    async def get_run(self, run_id: str) -> RunView: ...
    def subscribe(self, run_id: str, after_sequence: int = 0) -> AsyncIterator[AgentEvent]: ...

class AgentRuntime(Protocol):
    def execute(self, request: RunRequest, ctx: ExecutionContext) -> AsyncIterator[AgentEvent]: ...
    def resume(self, request: ResumeRequest, ctx: ExecutionContext) -> AsyncIterator[AgentEvent]: ...
    async def cancel(self, run_id: str) -> None: ...
```

Service 拥有 run 生命周期和事件发布；Runtime 产生执行事件，不能各自独立分配公共序列号。Service 订阅者断开不等于取消。V0.1 任务由 CLI 进程持有，退出时明确取消或在已持久化的等待点结束。

ExecutionContext 携带显式 IDs、配置快照、取消信号与必要依赖；不放入 checkpoint。RunRequest 包含 session_id、用户消息、client_request_id；ResumeRequest 包含 run_id、interaction_id、answer、client_request_id。重复请求按幂等键核对请求内容。

## ModelProvider

```python
class ModelProvider(Protocol):
    def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]: ...
    def capabilities(self, model_id: str) -> ModelCapabilities: ...
```

以流式为主接口，非流式响应可在适配层聚合。ModelRequest 包括结构化角色消息、工具 schema、输出限制、模型 ID、可选推理配置。ModelEvent 区分 text_delta、tool_call_delta、usage、completed、error；工具参数仅在完整组装和校验后执行。供应商私有的 reasoning/tool metadata 如恢复必需则以有类型的扩展字段保留，不假设所有模型支持相同能力。

## Tool 与 Workspace

```python
class Tool(Protocol):
    def definition(self) -> ToolDefinition: ...
    async def execute(self, args: dict, ctx: ToolContext) -> ToolResult: ...

class ToolProvider(Protocol):
    async def discover(self) -> list[Tool]: ...

class FileSystem(Protocol):
    async def read(self, path: str, offset: int, limit: int) -> FileRead: ...
    async def edit(self, request: EditRequest) -> EditResult: ...

class Terminal(Protocol):
    async def execute(self, request: CommandRequest) -> CommandResult: ...
```

ToolDefinition：name、version、description、JSON Schema、来源、风险提示、超时；超时为 null 时沿用执行器配置，否则采用两者中较小值。元数据不能扩大权限。ToolResult：status、结构化 content、错误码、artifact_refs、truncated。ToolContext：run/agent/workspace ID、授权后的参数、取消信号。工具不能自行获取全权限执行环境。写工具要求预期内容或哈希以发现并发修改；命令请求显式 cwd、超时与输出限制。

P1-04 调用准备将参数按固定工具版本严格校验并规范化为不可变 JSON，记录 SHA-256 摘要；准备不代表已授权。进程内授权绑定调用、run、workspace、工具名称、版本和参数摘要，令牌有有效期且只能原子消费一次，身份或参数不匹配时拒绝并销毁令牌。该存储仅供可信执行器在策略通过后使用，不持久化，进程重启后授权失效；P1-07 负责持久化记录与恢复。

P1-04 审计记录仅包含事件 ID、时间、可信 run/workspace ID、调用 ID 摘要、工具身份、参数摘要和固定状态，不包含原始参数、工具输出、令牌或异常文本。无效调用可以省略无法安全确定的身份字段。审计发送使用有界并发及超时；失败或无法确认必须向调用方报告，执行前审计失败时不得产生工具副作用。接收端确认不等同持久化，排序、去重和恢复由后续持久化层负责；忽略取消的接收端可能在超时后迟到，事件 ID 可供未来去重。调用方取消继续传播，关闭时不能确认后台任务结束必须报告失败。

审计记录按条写入，不提供原子性保证。批量场景（如 P1-09 checkpoint_guard 拒绝多个工具调用）遍历每条记录单独发送；遇到 AuditUnavailable 时设置失败标记但继续尝试后续记录，全部尝试后返回 AUDIT_UNAVAILABLE。已发送的记录可能已写入且不会回滚，部分记录可能成功写入、部分失败，所有工具调用均不派发。调用方不得假设审计失败意味着零记录写入，也不得假设成功意味着严格有序持久化。取消或失败可能留下部分记录；幂等重试须由外层协调。

P1-04 统一执行器先进行参数准备、授权和前置审计，再复查策略并启动可信处理器；前置 `started` 审计表示即将执行的意图，之后策略可能撤销而产生拒绝，不能单凭该事件断定副作用发生。前置审计失败不运行工具；执行后审计失败返回状态未知。开始执行的调用 ID 在本执行器生命周期内禁止重复，跨进程恢复仍由 P1-07 负责。超时或取消时副作用可能已发生，禁止盲重试；取消继续以 `CancelledError` 传播，附带结果也可通过执行器按调用 ID 查询，因为 Python 3.10 跨任务传播可能丢失异常附加字段。PostToolUse 拒绝只阻断后续行为，不改变已执行结果；输出先经可信脱敏器，失败或超出限额时不回退原始输出。执行器向处理器提供绑定调用和参数的一次性操作能力，而非完整 Workspace；超时、取消或处理器结束后该能力被撤销，但不能撤销已开始的操作。该视图不是 Python 沙箱；处理器、操作工厂和脱敏器均须由可信组合根提供，内置工具和组合根已接入；不支持的平台能力返回 `unsupported`，审计接收端由可信调用方提供，持久化仍由 P1-07 负责。文件后台线程被取消后会继续等待完成，不能确认关闭时明确报错。

P1-09 RuntimeRunner 在模型节点准备工具调用后、持久化检查点前，通过 checkpoint_guard 审查 proposed_state（含工具参数）。guard 返回值使用严格 `is True` 检查，非布尔真值（如整数 1）和异常（除 CancelledError）均视为拒绝。拒绝时遍历所有 prepared calls，通过 DurableToolExecutor.record_audit 记录 DENIED 阶段审计，仅含安全元数据（调用摘要、工具名称/版本、参数摘要），不含原始参数或凭据。审计按条发送，遇到 AuditUnavailable 或其他异常时设置失败标记但继续尝试后续记录，全部尝试后返回 AUDIT_UNAVAILABLE；所有审计成功后返回 PERSISTENCE_FAILED。已发送的审计记录可能已部分写入且不回滚，所有工具调用均不派发。guard 异常不输出到用户或审计文件，防止敏感错误信息泄漏。外部取消在审计过程中传播，不阻止取消传播。工具节点不执行，不产生副作用。bindings 字典复用首次 prepare_call 结果，缺失 binding 时视为审计系统故障返回 AUDIT_UNAVAILABLE。该机制为检查点持久化前的最后一道数据守卫，补充工具执行路径的运行时审计。

## Context 与 Hook

```python
class ContextProvider(Protocol):
    async def provide(self, request: ContextRequest) -> list[ContextItem]: ...

class Hook(Protocol):
    async def handle(self, event: HookEvent, ctx: HookContext) -> HookResult: ...
```

ContextRequest 包含 run_id、session_id、workspace_id、user_message、max_items（默认 10）、max_bytes_per_item（默认 2000）。ContextItem 包含 source、content、trust_level（trusted/untrusted）、metadata（dict）。工具调用和结果关联不可拆散。HookResult 支持 allow/deny/ask/modify，修改后必须重新校验。核心权限策略最终裁决，不能由插件覆盖。

P1-09 ContextProvider 仅在 context_snapshot 为 None 时调用，结果快照持久化并在恢复时复用，不重复调用 providers。结果须经数据守卫审查，拒绝已知凭据和敏感字段模式。RuntimeRunner 要求 context_providers 非空时必须提供 context_data_guard（同步 bool 函数）；新获取和快照恢复的 ContextItem（含 source/content/metadata）发送模型或写检查点前均审查，拒绝时 fail closed 返回 MODEL_ERROR 或 PERSISTENCE_FAILED。数据守卫无法识别未知秘密，调用方须提供全部已知凭据值。非持久运行也须审查以防模型外泄。外部取消传播给所有 providers；provider 自取消会取消所有 siblings。任一 provider 失败或审计拒绝终止运行，无可选静默降级。空快照持久化为 `[]`，不省略。恢复时依据 _is_recovery 标志（由 recover_tool/resume 设置）判断是否为恢复场景；快照缺失但配置了 providers 且 _is_recovery=True 时保守拒绝。ContextProvider 为可信协作式进程内代码，运行在完整进程权限下无技术隔离；契约要求不回调 RuntimeRunner、不访问 Workspace、不执行工具或产生副作用。trust_level 字段不因持久化提升，为远期策略参考数据，V0.1 不作为强制安全边界。metadata 不被剥离（作为 ReferenceBlock 一部分发送模型）。详见 ADR-030。

P1-04 进程内 Hook 按优先级升序及注册顺序串行运行，拒绝优先于等待和参数修改。Hook 接收不可变身份和 JSON 参数数据，不持有 Workspace 或授权能力；修改仅覆盖顶层参数，执行器必须重新校验和授权。异常、无效输出、超时和容量耗尽均拒绝；调用方取消继续传播。Hook 为可信、协作式异步代码，超时后无视取消的协程可能继续运行，关闭时若不能确认清理则报错；这不是任意 Python 代码的隔离机制。PostToolUse 不接受参数修改，不能撤销已执行的副作用。

## 事件契约

```json
{"version":"1.0","event_id":"evt_1","sequence":12,"session_id":"s1","run_id":"r1","agent_id":"a1","workspace_id":"w1","type":"tool.started","timestamp":"2026-01-01T00:00:00Z","data":{"tool_call_id":"t1","name":"read_file"}}
```

sequence 在 run 内单调递增；事件订阅至少一次投递，按 event_id/sequence 去重。终态唯一，流式 delta 可以批量持久化；工具结果和交互事件必须持久化。对外事件不包含 API key、内部敏感数据或模型私有推理内容。新增可选字段向后兼容，破坏性变化提升主版本。

事件：run.started、message.delta、message.completed、tool.started、tool.output、tool.completed、tool.failed、interaction.requested、interaction.resolved、run.waiting_user、run.completed、run.failed、run.cancelled；未来 context.compacted、task.updated、run.paused。

## V1.6 适配边界
ModelProvider 首个实现使用 OpenAI SDK，ToolRegistry/Executor 由核心维护并使用 Pydantic 参数模型；ORM/SDK 私有类型不得作为跨层契约。文件修改必须携带预期版本与唯一匹配约束；权限模式见 security.md。

## P1-02 进程内事件分发

`EventBus` 仅为同一事件循环内的活动订阅者按 run 分发已经分配序号的事件，不持久化、不重放，也不保证至少一次投递。每个订阅的队列有界且同一时刻只允许一个接收操作；任一目标队列满时整次发布失败，不向其他目标部分投递。订阅退出或总线关闭会唤醒等待中的接收者并丢弃未读事件；调用者负责超时、处理背压与清理。P1-07 的持久化事件与服务层负责提供公共协议中的重放和至少一次投递语义，不能以本地总线替代。

事件的 `data` 在构造后递归只读；JSON 序列化产生独立的普通对象。事件复制更新和总线发布均重新校验已知类型的必需字段，非法载荷不会分发。事件扩展字段仍应被消费者视为不可信数据。

P1-05 上下文构建以可信系统消息、结构化历史和工具快照为输入，拒绝历史中的系统角色、未配对或重复工具调用，并在模型不支持工具时拒绝工具历史。Context 层通过只读工具定义端口接收快照；调用方必须提供非零有效估算的可信 token 估算器及协议开销；输入和工具 schema 估算、协议开销、输出预留之和超出能力上限时明确失败。估算不能保证与供应商分词一致，不静默裁剪。

P1-05 OpenAI-compatible 适配使用 SDK 3.61.x 的异步流，关闭 SDK 隐式重试；在流建立之前对瞬态错误最多重试一次，遵循 Retry-After 且不超过截止时间。流建立后不重试；整次请求和读取共享截止时间，已输出的文本可能早于错误。认证、瞬态、协议和超时以固定脱敏错误码区分。工具调用直到流完整结束、身份唯一且所有参数通过注册快照校验后才逐一发布；不完整、非法或不匹配的调用不发布。流关闭不能确认时抛出脱敏清理异常；外部网络与模型可用性未由离线测试证明。

P1-08 的 `AgentService.list_sessions()` 先授权当前工作空间，再读取未归档会话；最多返回 10000 条，超限明确报错，不静默截断。读取无写入副作用，取消和数据库错误向调用方传播；结果为查询时的快照，调用方须在后续操作重新校验作用域。

P1-08 CLI 组合根为授权目录固定工作空间身份，拥有私有业务库、检查点、执行锁和审计文件；已有数据库版本不匹配时拒绝启动。模型端点、名称、能力、预算及凭据引用必须来自可信配置，凭据值不进入运行配置快照。创建资源失败或取消向调用方报告并清理已打开资源；未知外部操作仍按恢复契约停止。
