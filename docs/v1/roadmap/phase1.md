# Phase 1 实施路线与验收

## 工作包（串行，按依赖推进）

| ID | 交付 | 前置 | 验收 |
|---|---|---|---|
| P1-01 | 初始化 Python 工程、配置、ADR、测试框架 | 无 | uv sync、pytest、ruff 可执行；CLI entry point 可安装 |
| P1-02 | 核心契约、配置、依赖组装、SQLite ORM 与 Alembic 基线 | 01 | 状态/事件测试；临时库迁移、版本拒绝、DDL 等价性 |
| P1-03 | Workspace 文件、搜索、Shell 适配、只读 Git | 02 | 越界拒绝、冲突检查、宿主命令默认禁用 |
| P1-04 | Hook、Tool Registry/Executor | 03 | 参数校验、授权、拒绝与审计；不绕过 Workspace |
| P1-05 | ModelProvider、OpenAI SDK、假模型、Context Builder | 02,04 | 流式组装、预算、工具消息关系 |
| P1-06 | LangGraph Agent Loop | 05 | 假模型读→改→测→结束；迭代限制、取消 |
| P1-07 | 业务仓储、Checkpointer、AskUser、工具记录及恢复 | 06 | 重启恢复、未知副作用不盲重试、双库对账 |
| P1-08 | CLI 多轮、流式事件、非交互、取消 | 07 | 无 API/Node/Docker 即可运行；退出码测试 |
| P1-09 | E2E、安全、ContextProvider、文档、真实模型冒烟 | 08 | 可替换性集成测试、安全拒绝、恢复对账、真实模型固定文本验证；Python 3.10/3.14 各 506 passed |

每个工作包使用独立任务分支并增量提交，记录测试证据；不得以 mock 测试通过冒充真实模型或沙箱验证。若发现设计冲突，先更新 ADR 和契约，再实现。V0.1 对外宣称的能力必须符合 PRD 验收；若未实现可靠沙箱，显式标明宿主执行限制。

## 远期路线

| 版本 | 核心能力 | 主要扩展点 |
|---|---|---|
| V0.2 | 压缩、Mem0 OSS 集成验证及长期记忆、代码检索 | ContextProvider、MemoryPolicy、Mem0 adapter、预算/压缩策略 |
| V0.3 | Skill、MCP、插件、完整 Hook、记忆自动提取联动 | ContextProvider、ToolProvider、Hook |
| V0.4 | 常驻 API、后台任务、重连 | AgentService、事件存储、调度与租约 |
| V0.5 | Web UI | 独立仓库、OpenAPI/SSE |
| V0.6 | 子 Agent、长任务 DAG、Worktree、记忆共享隔离 | AgentDefinition、Task、Workspace、Scheduler |
| V0.7 | 工作流、条件、循环、人工介入 | Workflow Engine 调用 AgentService |
| V1.0 | 远程执行与完整平台 | Runtime/Workspace 适配与授权 |

## 扩展性验收

使用假的 ModelProvider、ToolProvider、ContextProvider、Hook、Workspace 测试替换能力，验证无需修改核心循环。不要为尚不明确的 scheduler/workflow 定义大量空接口；保留稳定 ID、事件和 service 边界即可。未来需求出现时新增 ADR。

旧八工作包编号映射：01/02 不变；旧 03 拆为 03/04；旧 04–08 对应新 05–09。迁移基线提前至 02，持久化集成在 07。已有仓库须核对实际进度，不重复实现。

## V1.9 分支执行与交接
| 工作包 | 建议分支 |
|---|---|
| P1-01 | `feat/P1-01-bootstrap` |
| P1-02 | `feat/P1-02-infrastructure` |
| P1-03 | `feat/P1-03-workspace` |
| P1-04 | `feat/P1-04-tools-hooks` |
| P1-05 | `feat/P1-05-model-context` |
| P1-06 | `feat/P1-06-runtime` |
| P1-07 | `feat/P1-07-persistence-interaction` |
| P1-08 | `feat/P1-08-cli` |
| P1-09 | `feat/P1-09-system-validation` |

每次开始先检查 Git 状态及前置工作包是否进入已确认基线；续接任务复用分支。首次空仓库最小基线初始化后再创建 P1-01 分支。完成当前工作包后更新 STATUS、运行测试、保存本地提交，报告待合并状态；由用户授权合并。默认前置工作包合并后才创建依赖它的分支，其他基线需用户确认。不得自动合并、push 或删除分支。详见 [AGENTS.md](../../AGENTS.md)。
