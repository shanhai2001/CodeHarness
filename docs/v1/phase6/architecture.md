# V0.6 总体架构与范围
设计基线：V1.9 + V0.2～V0.5。版本目标：本地单用户、单执行宿主、多 Agent 有界并行开发；保留独立 CLI，服务模式承担跨客户端持久任务。不是通用工作流引擎，不接入外部 Codex/Claude CLI，不做分布式调度。外部 CLI adapter 可在后续单独立项，当前每个角色均运行 CodeHarness 原有 Runtime。

```mermaid
flowchart TD
 U[CLI / Web] --> S[AgentService]
 S --> O[TaskCoordinator]
 O --> P[Planner Run]
 O --> D[Persistent Task DAG]
 D --> Q[Existing RunScheduler]
 Q --> A[Developer Run A]
 Q --> B[Developer Run B]
 A --> W[Worktree A]
 B --> X[Worktree B]
 D --> I[Integration Manager]
 I --> R[Review / Test Run]
 R --> H[User approval]
 H --> T[Optional publish to main]
```
所有角色复用 StateGraph、ModelProvider、ContextBuilder、ToolExecutor、Hook、Skill/MCP、Checkpoint、Tool Journal。TaskCoordinator 负责跨 Run 的持久化任务依赖、资源预算和集成，不进入模型工具循环；不是第二套 RunScheduler。协调器只消耗短事务，不占 Run 执行槽，Planner/Review 属于真实 Run，占槽。V0.7 再提供用户自定义节点、条件、循环和可视化编辑；V0.6 只实现固定的计划→确认→开发→集成→验收协议及有界重规划。

## 模块边界（实际目录以 P6-01 审查为准）
| 模块 | 职责 |
|---|---|
| agent/tasks/contracts.py | TaskGroup、Task、PlanRevision、Attempt DTO |
| agent/tasks/coordinator.py | 状态归并、依赖就绪、事件、恢复 |
| agent/tasks/planner.py | 结构化计划、校验、变更提案 |
| agent/tasks/roles.py | AgentDefinition revision、权限交集、交接 |
| agent/scheduler/ | 扩展原调度器、预算、资源锁 |
| workspace/git/worktrees.py | 受控 Git 操作和资源日志，不依赖 LLM |
| agent/tasks/integration.py | 集成顺序、审查、测试、发布审批 |
| infrastructure/repositories/ | SQLite 新实体、事务与迁移 |
| interaction/api、cli | 原 Service 门面、查询和命令 |
| web/features/task-groups | 前端任务树、角色状态与 Diff |

## 不变量
- 一个数据目录只有一个执行宿主；禁止用多 Uvicorn worker 获得并行。单 Agent 模式仍默认单执行槽。
- 同一 session 至多一个活跃 Run；每个子任务独立 session/thread，重试保留 attempt 历史。父任务不是占槽等待子任务的 Run。
- Task 是业务工作单元，Run 是一次实际执行，TaskGroup 是用户长任务聚合。AgentDefinition 是角色配置，不是进程。
- 每个并行写任务独占 Worktree，且有明确输入 SHA；Worktree 不是沙箱。原项目 main 和用户工作区默认不修改。
- 所有权限只能收紧；交接数据不能授权；模型不能创建任意宿主进程、修改 Git 管理元数据或扩大作用域。
- SQLite 仍为业务关系存储，Milvus Lite 仍为长期记忆；不强制 Docker/Redis/PostgreSQL。
