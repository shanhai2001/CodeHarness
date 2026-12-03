# 总体架构

## 逻辑关系

```mermaid
flowchart TD
  CLI[CLI] --> S[Agent Service]
  WEB[独立 Web 仓库] --> API[HTTP / SSE 可选]
  API --> S
  S --> A[Agent Runtime / LangGraph]
  A --> C[Context Builder]
  A --> T[Tool Executor]
  T --> W[Workspace]
  C --> W
  A -.生命周期.-> H[Hook Manager]
  T -.权限与审计.-> H
  C -.压缩等事件.-> H
  A --> P[Persistence Ports]
  P --> DB[SQLite / Checkpointer]
```

| 层 | 职责 | 禁止事项 |
|---|---|---|
| Interaction | CLI/API 适配、Agent Service、事件呈现 | 直接修改 graph state、调用文件底层 |
| Agent | Runtime、模型、工具、会话和任务编排 | 依赖 CLI/FastAPI/React |
| Context | 信息提供、消息组装、预算、未来压缩与记忆 | 执行任务循环、提升不可信内容权限 |
| Hook | 生命周期扩展、策略判断、审计 | 直接操作 Runtime 私有状态、绕过安全策略 |
| Workspace | 文件、搜索、命令、Git、执行隔离 | 依赖模型或 LangGraph |

`contracts` 只放真正跨模块的稳定数据结构与端口；具体模块的私有接口留在该模块。`infrastructure` 实现持久化、事件、配置、日志等端口。`bootstrap.py` 是唯一组合根，负责创建依赖和资源释放。禁止通过全局可变单例共享会话或工具状态。

## 目录（近期实际创建）

```text
codeharness/
  src/codeharness/
    contracts/           # IDs, requests, events, execution context
    interaction/        # service, cli
    agent/              # runtime/langgraph, models, tools, sessions
    context/            # builder, providers, budget
    hooks/              # manager, policy
    workspace/          # local, filesystem, search, terminal, git
    infrastructure/     # sqlite, checkpoint, config, events
    bootstrap.py
  tests/{unit,contract,integration,e2e}/
  docs/
  pyproject.toml
  AGENTS.md
```

远期模块按需加入：agent/tasks、subagents、workflows；context/memory、skills、mcp、compaction；workspace/worktree、remote、snapshots、lsp；interaction/api。不要为每个名词创建空目录。

## 扩展边界

- 模型：ModelProvider + capability 描述，不把供应商请求格式泄露到 Runtime。
- 工具：ToolRegistry/ToolProvider；注册时检查命名冲突、版本、schema 和来源。执行器统一授权与审计。
- 上下文：ContextProvider 提供结构化信息；Builder 负责组装、排序和预算；压缩作为独立策略。
- Hook：注册、确定顺序、结果合并；安全策略与扩展 Hook 分离，第三方 Hook 不可放宽强制策略。
- Workspace：能力型端口（文件、搜索、终端、Git），不是所有 Workspace 都必须具有 Git 或 Shell。
- Runtime：LangGraph 实现封装内部 checkpoint/state；公共 RunStatus 不依赖框架类型。
- 多 Agent：每个 Run 显式携带 agent/session/workspace ID，未来增加 scheduler，不在单 Agent Loop 硬编码父子调度。

## 资源生命周期

进程拥有配置、存储、模型客户端；Run 拥有不可变配置快照、取消信号、事件序列上下文；工具拥有具体操作资源。终止时释放进程、文件和连接。CLI 退出后默认没有后台任务；常驻服务属于后续阶段。

V1.6 实施选型：OpenAI SDK 模型适配、自有工具执行器、Pydantic 配置/参数校验、SQLite + SQLAlchemy/Alembic/aiosqlite 与独立 AsyncSqliteSaver；本地 CLI 不依赖 Docker 或数据库服务。详见 [技术选型](technology_choices.md)。

V1.7 记忆选型：短期 LangGraph State + AsyncSqliteSaver；长期 Mem0 OSS（V0.2），通过 ContextProvider 与轻量 MemoryPolicy 接入。详见 [记忆设计](../design/memory.md)。

V1.8：长期记忆首选 Milvus Lite，经 Mem0 官方 adapter 本地接入；不改变五层架构、SQLite 或 V0.1 范围。
