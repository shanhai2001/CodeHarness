# 文件级工程结构
标记 P1-xx 表示首次落地工作包；未来文件只在需求落实时创建。每个 Python 包按需要建立 __init__.py；禁止空壳。以下是建议文件粒度，简单模块可合并并记录 ADR。

## 核心仓库 codeharness
```text
codeharness/
  pyproject.toml                 # P1-01 依赖、entry point、ruff、pytest
  alembic.ini                    # P1-02 迁移配置
  migrations/                    # P1-02 Alembic env.py 与 versions/
  uv.lock                        # P1-01 真实解析后生成
  README.md / AGENTS.md
  docs/                          # 本设计包
  src/codeharness/
    bootstrap.py                 # P1-02 组合根，资源创建与释放
    contracts/
      ids.py                     # P1-02 UUID、稳定调用 ID
      messages.py                # P1-02 角色、内容块、工具调用与结果
      requests.py                # P1-02 RunRequest、ResumeRequest
      events.py                  # P1-02 事件信封和 payload
      execution.py               # P1-02 RunStatus、ExecutionContext
      errors.py                  # P1-02 公共错误与分类
    interaction/
      service.py                 # P1-02 接口；P1-07 生命周期实现
      cli/main.py                # P1-01 entry point；P1-08 命令
      cli/render.py              # P1-08 Rich 渲染、JSONL
      cli/questions.py           # P1-08 终端单选、多选、审批
      api/                       # V0.4 router、auth、sse
    agent/
      definition.py              # P1-02 不可变配置快照
      runtime/base.py            # P1-02 Runtime 协议
      runtime/langgraph/graph.py # P1-06 编译图
      runtime/langgraph/state.py # P1-06 私有 graph state
      runtime/langgraph/nodes.py # P1-06 节点；复杂后拆分
      runtime/langgraph/routing.py # P1-06 条件边
      runtime/langgraph/runtime.py # P1-06 事件转换、取消、恢复
      models/base.py             # P1-05 provider 端口
      models/schema.py           # P1-05 请求、响应、capability
      models/registry.py         # P1-05 按配置选模型
      models/openai_compatible.py # P1-05 真实适配
      tools/base.py              # P1-04 Tool、ToolProvider
      tools/schema.py            # P1-04 定义、结果、调用上下文
      tools/registry.py          # P1-04 注册、冲突、allowlist
      tools/executor.py          # P1-04 授权与执行；P1-07 记录恢复
      tools/builtin/files.py     # P1-04 read/write/edit/list
      tools/builtin/search.py    # P1-04 grep
      tools/builtin/shell.py     # P1-04 受约束命令
      tools/builtin/git.py       # P1-04 diff
      tools/builtin/ask_user.py  # P1-07 交互描述，非普通执行器
      sessions.py                # P1-07 会话管理及存储端口
      tasks/ subagents/ workflows/ # V0.6+ 扩展
    context/
      base.py                    # P1-05 ContextProvider
      builder.py                 # P1-05 消息组装
      budget.py                  # P1-05 Token 估算与预算
      providers.py               # P1-05 system/project/history
      compaction/                # V0.2+
      memory/                    # V0.2，Mem0 验证后按需创建
        contracts.py             # 统一端口
        schemas.py               # 业务记忆数据结构
        policy.py                # 轻量业务策略与安全约束
        manager.py               # 操作协调
        provider.py              # 上下文注入
        adapters/mem0.py         # SDK 适配
      skills/ mcp/               # V0.3+
    hooks/
      base.py                    # P1-04 HookEvent/Result
      manager.py                 # P1-04 有序分发
      policy.py                  # P1-04 强制权限策略
    workspace/
      base.py                    # P1-03 能力型端口
      local.py                   # P1-03 LocalWorkspace
      paths.py                   # P1-03 根目录约束、路径安全
      filesystem.py              # P1-03 有界读写、冲突检查
      search.py                  # P1-03 文件与内容搜索
      terminal.py                # P1-03 超时、输出、进程管理
      git.py                     # P1-03 只读 diff
      worktree/ sandbox/ remote/ snapshots/ lsp/ # 按需扩展
    infrastructure/
      config.py                  # P1-02 配置合并与校验
      logging.py                 # P1-02 脱敏与结构化日志
      persistence/ports.py       # P1-02 仓储契约
      persistence/sqlite.py      # P1-02 engine/session；P1-07 仓储与事务
      persistence/models.py      # P1-02 ORM 映射；P1-07 仓储使用
      checkpoints.py             # P1-07 框架 saver 工厂（适配边界）
      events.py                  # P1-02 内存发布；P1-07 持久化
  tests/
    unit/ contract/ integration/ e2e/
    fixtures/                    # 假模型、临时 Git 仓库
```
## Web 仓库 codeharness-web（V0.5）
```text
codeharness-web/
  package.json / lockfile / tsconfig.json / vite.config.ts
  src/
    app/App.tsx                  # 路由与应用装配
    app/providers.tsx            # 全局依赖
    pages/WorkspacePage.tsx
    features/chat/ChatPanel.tsx
    features/chat/MessageList.tsx
    features/chat/Composer.tsx
    features/sessions/SessionList.tsx
    features/interactions/QuestionPanel.tsx
    features/interactions/ApprovalPanel.tsx
    features/diff/DiffPanel.tsx
    features/settings/SettingsPage.tsx
    components/                  # 通用 UI
    services/api/client.ts       # HTTP、身份验证、错误映射
    services/api/generated.ts    # 从锁定版本 OpenAPI 生成
    services/events/stream.ts    # SSE、重连与 cursor
    services/events/reducer.ts   # 幂等事件归并
    stores/                      # 服务端投影、UI 状态分离
    types/events.ts              # 从事件契约生成或校验
  tests/                         # 单元、契约、E2E
  docs/ README.md AGENTS.md
```
两个仓库不共享源码路径，不要求前端安装 Python。后端发布协议文件与版本，前端 CI 对照固定版本；跨仓库变更先增加兼容字段再迁移客户端。未来 IDE 客户端复用同一协议。

V1.8：Mem0 adapter 内配置 Milvus Lite，不额外创建向量库 adapter；建议运行时数据位于 `~/.codeharness/memory/`，不写入业务仓库。
