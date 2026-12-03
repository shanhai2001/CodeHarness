# Runtime、Context 与动态注册集成

## 快照和装配
在 AgentService start_run 的可信装配阶段读取配置与授权，生成 CapabilitySnapshot，记录 registry_revision；工具集合在 run 内不可变，撤销/漂移使条目不可用而非偷偷替换。内置 ToolRegistry 保留唯一名称；MCP adapter 和 Skill 激活工具通过 ToolProvider 注册。ContextBuilder 只读取 catalog 及已获取的资源，不在每次 build 自动访问第三方。显式 Skill 请求未加载时优先分配预算；必要指令放不下则明确 CONTEXT_LIMIT 而不是截断关键约束。schema 本身计入 V0.2 Token 预算，过多工具采用确定性 allowlist/分组（初版不实现自动工具路由模型）；必要工具放不下提示用户缩减。未选入的工具调用返回 NOT_FOUND/PERMISSION_DENIED，不动态绕过清单。

## 与 LangGraph 集成点
| 节点 | V0.3 行为 |
|---|---|
| build_context | 注入 catalog、已激活 Skill、授权资源引用；沿用 MemoryProvider |
| model | model.before/after；结构化工具调用组装 |
| prepare_tool | 版本、参数、安全、pre hook；形成不可变审批请求 |
| ask/approval | 复用 interaction schema + interrupt；不在该节点执行副作用 |
| execute_tool | 复核快照、journal、执行适配器、记录结果 |
| after_tool | post hook、结果进入历史；禁止任意修改历史 |
| compact | before/after hook；保留 tool pairs、关键约束与 active skill 引用 |
| finalize | 持久化唯一终态、事件、关闭连接；经验提取沿用 V0.2 |

实际图若节点不同先映射，不为命名重构整个 runtime。不得在 graph State 存 SDK client 或 Hook 进程。状态持久化新增字段提供默认值和版本，旧会话可读；恢复等待中的旧 run 若无扩展快照按原能力继续，不自动升级配置。

## 示例任务（验收，不是运行结果）
用户在可信配置中启用 code-review Skill 和已授权的本地测试 MCP；显式选择 trusted 并允许指定 server，Agent 读取 Skill、用内置 git_diff、调用 MCP fixture 的只读测试报告工具；若 pre hook 拒绝危险操作，则模型收到结构化拒绝并继续安全步骤。用户对外部写操作选择拒绝，journal 不进入执行；关闭 CLI 后恢复等待任务，若 schema 变更则重新确认而不是直接写入。验证过程使用临时 repo 及假 server，不要求真实外部账号。

## 客户端一致性
CLI 人工交互通过 AgentService；非交互模式保持已有 JSONL/退出码和可恢复等待，不能自动确认。扩展清单、连接状态、来源和审批理由可显示，秘密不显示；后续 Web 通过同一领域契约，不在 V0.3 创建 API 或前端。公开事件由 Service 单调序列化，SDK 通知不直接作为公共事件发布。
