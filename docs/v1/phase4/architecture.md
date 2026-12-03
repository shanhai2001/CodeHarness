# V0.4 服务化架构

## 范围与交付
实现本机单用户常驻 Agent Service、FastAPI REST、SSE、可重连客户端、任务调度及恢复；保留独立 CLI，V0.5 才开发 React。Task 在本阶段指 Run 调度单元，不创建多 Agent Task/DAG 模型。继续采用 Python、uv、LangGraph、SQLite、Mem0 + Milvus Lite（依实际 V0.2 验收结果）、V0.3 扩展系统。不引入 Redis、PostgreSQL、Celery、Docker 强制依赖。

```mermaid
flowchart TD
 CLI[独立 CLI] --> Local[本地 AgentService]
 Remote[服务客户端 / 未来 Web] --> API[FastAPI REST/SSE]
 API --> S[常驻 AgentService]
 S --> Q[Run Scheduler]
 Q --> R[既有 LangGraph Runtime]
 Local --> R
 R --> C[Context / Memory / Skills]
 R --> T[ToolExecutor / Workspace / MCP / Hook]
 S --> E[持久化 Event Store]
 R --> D[SQLite / Checkpointer / Artifacts]
 E --> D
```
图中 Local 与 S 是替代运行模式：同一数据目录同一时刻仅一个执行宿主，不允许两个实例同时持有；不同数据目录不代表同一工作区可安全并行。

## 职责与文件建议
| 路径（相对 src/codeharness） | 职责 |
|---|---|
| interaction/api/app.py | app factory、lifespan、依赖注入 |
| interaction/api/routes/ | workspace/session/run/events/health 路由 |
| interaction/api/schemas.py | DTO、响应投影、版本映射 |
| interaction/api/auth.py | 本机认证、Origin/Host、授权依赖 |
| interaction/api/sse.py | SSE 编码、cursor、断开处理 |
| interaction/cli/ | serve 与显式服务客户端，保留直连模式 |
| interaction/service/ | 复用现有 AgentService，协调持久化与调度 |
| agent/scheduling/ | 有界调度、取消、等待交互、恢复协调 |
| infrastructure/persistence/ | SQLAlchemy 仓储、事务、迁移 |
| infrastructure/ownership/ | OS 锁、租约、工作区锁 |
| infrastructure/observability/ | 脱敏日志、指标、健康状态 |
实际路径以 P4-01 盘点为准，不因命名差异重构，不预建空目录。API 不直接调用 LangGraph、模型 SDK 或数据库；仅 bootstrap 装配依赖。AgentService 领域接口不依赖 FastAPI 类型。SSE 和 CLI 消费同一事件信封。

## 接口边界（示意）
```python
class RunScheduler(Protocol):
    async def notify(self, run_id: str) -> None: ...
    async def cancel(self, run_id: str) -> None: ...
    async def shutdown(self, deadline_seconds: float) -> None: ...
class EventReader(Protocol):
    async def read_after(self, run_id: str, sequence: int, limit: int) -> list[AgentEvent]: ...
    async def bounds(self, run_id: str) -> EventBounds: ...
```
AgentService 仍为唯一 start/resume/cancel 状态变更入口；notify 仅唤醒扫描，不是可靠队列。RunHandle 保持原契约，新增查询 DTO 必须向后兼容。运行任务不归 HTTP request 或 SSE generator 所有。任务句柄与取消信号只在内存，数据库为可恢复状态来源。

## 运行模式
`codeharness` 默认独立模式，`codeharness serve` 显式常驻；`codeharness --server ...` 为建议客户端入口（以实际 CLI 参数为准）。CLI 不自动寻找/启动服务，不隐式接管。API extra 可选安装；未装提示安装方式。Uvicorn 单 worker、禁 reload；服务只监听回环。常驻不等于系统开机自启，不承诺进程被杀后仍运行。不同客户端订阅同一个 run，不启动重复执行。默认单执行槽；后续多 Agent 并发不在本版本。
