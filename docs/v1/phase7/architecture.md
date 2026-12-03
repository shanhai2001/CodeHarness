# V0.7 总体架构与范围
目标：在 V0.6 已验收的多 Agent 能力之上，实现用户定义、保存、发布、执行、观察与恢复的通用工作流；支持串行、并行、条件、有限循环、人工问答/审批、自动拆任务、独立角色配置及模板。保留原 CLI、普通 Chat、TaskGroup；不改变五层架构，不强制 Docker、Redis、PostgreSQL，不引入外部 Coding CLI、分布式调度、插件市场或任意 Python 节点。

```mermaid
flowchart TD
 UI[Web Canvas / CLI YAML] --> S[AgentService]
 S --> V[Workflow Catalog / Validator]
 V --> C[Workflow Coordinator]
 C --> N[Node Adapter Registry]
 N --> A[Agent Run]
 N --> T[TaskCoordinator / TaskGroup]
 N --> H[Interaction Manager]
 A --> R[Existing RunScheduler]
 T --> R
 R --> L[LangGraph StateGraph / ToolExecutor]
 C --> D[SQLite workflow journal / events]
 T --> G[Worktree / Integration Manager]
```

WorkflowCoordinator 管理跨执行单元的控制流，不是第二套 RunScheduler；其 tick 不占 Agent slot。Agent 节点提交独立 Run，TaskGroup 节点委托 V0.6 现有 Coordinator，禁止直接启动模型或工具。运行级资源预约由同一仲裁器处理，父级不能持有子级需要的执行槽或排他锁。条件/循环/并行是确定性控制节点，不调用模型，LLM 只能提供经校验的结构化结果。WorkflowRun、NodeExecution、TaskGroup、Task、Run 独立标识，不混用状态。

| 模块（候选路径） | 职责 |
|---|---|
| agent/workflows/contracts.py | definition、revision、run、node execution |
| agent/workflows/validator.py | schema、引用、类型、结构、权限、预算校验 |
| agent/workflows/catalog.py | 草稿、发布、导入导出、模板 |
| agent/workflows/coordinator.py | 持久化推进、取消、恢复 |
| agent/workflows/adapters.py | Run/TaskGroup/interaction/控制节点适配 |
| agent/workflows/conditions.py | 有限结构化条件解释器 |
| infrastructure/repositories | SQLite、事件、迁移 |
| interaction/api、cli | 原服务门面扩展 |
| web/features/workflows | React Flow 编辑器与运行监控 |

采用结构化 block AST（sequence/parallel/if/loop）作为唯一执行语义，叶节点为 agent/task_group/ask_user/approval；画布是 AST 投影而不是另一种定义。禁止任意回边、隐式 join 和任意代码；循环必须显式 loop 容器。这样保证嵌套分支合流、取消与恢复可预测；V0.7 不支持任意非结构化图、递归工作流或动态扩展图。V0.6 Task DAG 仍由 TaskCoordinator 管理，不能用工作流循环绕过其验证。P7-01 以真实 V0.6 代码确定实际目录与兼容迁移，不能凭本文覆盖已有实现。
