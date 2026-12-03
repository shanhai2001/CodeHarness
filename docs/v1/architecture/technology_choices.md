# 技术选型与取舍（V1.9）

2026-12-01 确认的设计决策。选型依据是本地优先、独立 CLI、可测试的执行边界、减少重复开发、按需扩展；不代表已经完成依赖兼容性或性能验证。

| 决策 | 采用 | 未采用 / 延后 | 原因与代价 | 重新评估条件 |
|---|---|---|---|---|
| 模型接入 | 自有 ModelProvider + OpenAI SDK，先 OpenAI-compatible | LangChain Models、LiteLLM、裸 HTTP；Anthropic 原生后续 | SDK 降低传输维护成本，自有协议保留供应商能力；需维护流式协议转换与厂商差异 | 第二种原生协议有实际需求，或适配成本显著增长 |
| 工具系统 | 自有 ToolRegistry/ToolExecutor、Pydantic、复用协议转换 | 直接依赖框架 ToolNode 或完全自研校验 | 授权、审计、恢复集中控制；多写调度与测试代码 | 框架能满足同等副作用与安全契约时再评估 |
| 文件编辑 | write_file + 唯一精确字符串 edit_file | apply_patch、AST、LSP | 通用、可验证、不绑定语言；大范围重构不够高效 | 多文件补丁或语义重构成为常见需求 |
| Shell | read-only / workspace-write / trusted | 默认宿主执行、强制 Docker、立即自研 OS 沙箱 | 默认安全边界明确、安装轻；可信宿主执行无隔离，安全模式能力受限 | 不可信代码执行或多租户需求，必须先具备真实隔离 |
| 数据库 | SQLite + SQLAlchemy 2.x ORM + Alembic + aiosqlite | PostgreSQL、Redis、双数据库适配、手写迁移器 | 无服务依赖、结构化查询和成熟迁移；ORM 增加抽象成本，SQLite 单写者、DDL 事务须专项验证 | 实测并发/部署瓶颈或多机共享需求 |
| 配置 | Pydantic 校验，默认/全局/授权项目/环境/CLI 分级 | 全量环境变量、远程配置中心、自动信任项目配置 | 易本地使用、可复现；需处理合并及信任等级 | 多用户集中治理需求 |
| Runtime | Python + LangGraph StateGraph | 完全自研执行图、直接使用高层预构建 Agent | 复用中断与持久化，同时掌握循环；需处理节点重放及外部副作用 | 框架无法满足关键恢复契约 |
| 客户端 | Typer/Rich/prompt_toolkit；可选 FastAPI REST/SSE；React/TS/Vite 独立仓库 | 必须启动 Web、CLI 依赖 HTTP | 核心可独立运行；需维护统一事件契约 | 客户端交互需求变化 |
| 短期记忆 | State + AsyncSqliteSaver；业务消息独立存储 | 自研 checkpoint、纯 JSONL | 框架原生恢复与 SQL 查询；双文件需对账 | 恢复能力或性能实测不满足 |
| 长期记忆 | Mem0 OSS + 轻量 MemoryPolicy + ContextProvider | LangMem 不再同级候选；Letta/Claude-Mem 仅参考；不自研完整治理引擎，不采用托管 Mem0 Platform | 复用通用提取、检索、更新、去重与历史能力；生态及 Runtime 独立性符合需求；需承担向量存储、Embedding、额外模型调用及适配成本 | V0.2 集成门槛不满足、维护或资源成本不可接受时另立 ADR |
| 工程知识 | Markdown + Git，优先试用 ce-compound | 独立 Memory 服务、盲目自动提升规则 | 跨 Agent 可共享，可审查；需要主动检索及维护 | 经验证确有自动化或检索瓶颈 |

## 实施边界

V0.1 仅实现 phase1.md 范围。模型名称、tokenizer、具体依赖版本通过工作包核实，不硬编码。保留必要端口，不实现备用后端空壳。所有安全约束独立于配置覆盖优先级；第三方模型或插件输出不是可信指令。

## 其他既有基础选型
Python 优先利用 LangGraph 及模型生态；Go/Rust 可用于未来性能敏感组件，但当前跨语言集成成本无必要。uv 统一依赖解析和锁文件，Poetry 是替代而非不兼容方案；pytest 与 Ruff 分别承担测试及静态检查。API 与 Web 技术栈保留规划，非 V0.1 运行依赖。上述补充属于设计取舍，不代表做过基准测试。

## V1.7 记忆取舍补充
选择 Mem0 的依据包括用户对项目知名度与生态成熟度的偏好、独立于 Runtime 的接口以及本地 Python 库接入方式；知名度不等于已验证的可靠性。LangMem 原生集成有优势，但避免同时维护两个记忆引擎。Letta 与 Agent Runtime 重叠，Claude-Mem 的会话捕获机制仅供参考。通用治理优先复用，经验证缺失的业务约束才补充。SQLite 仍是唯一业务关系数据库；Mem0 向量索引是独立记忆设施，首选 Milvus Lite（ADR-025），不提前承诺其并发能力。

## V1.8 向量存储取舍
| 方案 | 决策 | 理由与代价 |
|---|---|---|
| Milvus Lite | 首选，集成待验证 | 用户选择；Mem0 官方适配；本地持久化，无独立服务；需验证平台、依赖、过滤和进程锁 |
| Qdrant Local | 备选，不并行实现 | Mem0 默认集成有优势，但当前不维护两套后端 |
| Milvus Standalone / Distributed | 延后 | 可服务多进程/规模化需求，但增加部署与运维成本 |
| 纯文件/FTS5 | 暂不替代 Mem0 | 无 Embedding 依赖且可读性高，但需另行验证记忆归纳和召回能力 |
重评条件：平台安装不兼容、持久化或隔离不达标、资源成本过高、并发要求超出 Lite 能力。未进行性能基准，不声称 Milvus 优于 Qdrant。只通过 Mem0 使用向量后端，不另写 Milvus 适配器。

## V1.9 Git 工作流取舍
| 方案 | 决策 | 原因与代价 |
|---|---|---|
| 轻量 GitHub Flow 风格 | 采用 | 独立任务分支、稳定 main、人工确认合并；增加审查和集成步骤，不强制远端或 PR |
| 直接 main 开发 | 不采用 | 操作简单，但未验证改动直接污染稳定基线 |
| 完整 Git Flow | 暂不采用 | develop/release/hotfix 等长期分支增加当前串行开发复杂度 |
| 每会话新建分支 | 不采用 | 打断任务连续性、产生冗余分支 |
| 每任务强制 Worktree | 延后 | 当前单 Agent 串行任务用分支即可；并行写任务时再引入 |

重评条件：多版本维护、多人并行或集成瓶颈。主分支保护的技术强制措施（例如远端规则、CI）须按实际仓库配置另行验证；参见 ADR-026。
