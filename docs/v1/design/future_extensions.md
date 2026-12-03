# 远期扩展：边界与演进条件
| 功能 | 接入点 | 未来需要新增的设计 | 当前不得假装支持 |
|---|---|---|---|
| Compaction | ContextBuilder、ContextProvider | 摘要版本、工具对保留、恢复、预算测试 | 自动压缩 |
| Memory | ContextProvider、存储端口 | 会话/项目/用户作用域，检索、删除、来源 | 跨会话记忆 |
| Skill | ContextProvider + ToolProvider | SKILL.md 元数据、按需加载、脚本权限、信任 | 自动执行脚本 |
| MCP | ContextProvider 资源 + ToolProvider 工具 | 连接生命周期、工具命名、权限、超时 | 任意服务可信 |
| Multi-Agent | AgentDefinition、AgentService、Run parent | 调度、任务 DAG、子会话、消息协议、预算继承、取消传播 | 自动多 Agent |
| Workflow | AgentService 上层 | 版本化 DAG、条件、循环上限、审批、持久化、节点输出契约 | 将工作流硬编码到 Agent Loop |
| Worktree/Remote | Workspace ports | 分支管理、隔离、集成冲突、远程身份与取消 | cwd 等于沙箱 |
| 常驻服务 | AgentService、事件存储 | 多客户端、任务所有权、租约 fencing、重连、身份验证 | CLI 退出后继续执行 |

多 Agent 设计：Task 与 Run 分离；Task 包含 goal、acceptance、dependencies、parent_task_id、assigned_agent_id，Run 是一次尝试。调度器检查 DAG 无环，依赖完成后才执行；用户可澄清与确认计划。不同写任务默认独立工作树，集成由专门任务执行，不能把并行修改同一目录当作隔离。任务状态与 Run 状态分别维护。Workflow 可使用 LangGraph 或独立引擎，但调用 AgentService 而非单 Agent 的私有节点。

扩展验收：新增 Provider、Tool、ContextProvider、Hook、Workspace 替身，不修改 Agent Loop；未来接口在真实需求落地时用 ADR 固定。稳定 ID、版本和事件协议比提前创建空类重要。

V1.7：长期记忆采用 Mem0 OSS，轻量 MemoryPolicy 与集成验证见 [memory.md](memory.md) 和 [memory-poc.md](../roadmap/memory-poc.md)。SQLite 为唯一当前数据库技术，保留仓储端口而不开发 PostgreSQL adapter。真实 OS 沙箱、apply_patch、AST/LSP 按实际需求扩展。

V1.8：Milvus Lite 首选；多进程共享需求出现后再评估 Memory Service 或 Milvus Standalone，迁移须验证。

V1.9：未来并行写任务默认使用独立任务分支与 Git Worktree，调度器核对工作区归属与基线，集成任务负责测试和冲突处理；合并稳定主分支须遵守授权策略。当前 CodeHarness 开发过程仅需任务分支，不提前实现产品自动 Worktree 调度。
