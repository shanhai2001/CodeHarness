# CodeHarness V0.7 详细开发方案

**Workflow Engine / Visual Orchestration**　设计日期：2026-12-03。

继承 V1.9、V0.2～V0.6；支持串行、并行、条件分支、有限循环、人工介入、角色绑定、YAML/JSON 导入导出、可视化编辑、版本冻结和持久化恢复。保留 CLI 独立运行、单宿主、SQLite、LangGraph、Mem0/Milvus Lite、Skill/MCP/Hook、双仓库和原 TaskCoordinator。

## 阅读顺序
- [总体架构](architecture.md)
- [DSL、变量、版本与校验](definition.md)
- [节点语义与控制流](execution.md)
- [调度、预算及恢复](scheduler-recovery.md)
- [权限与人工介入](security.md)
- [数据库、配置、REST/SSE 与 CLI](persistence-api.md)
- [可视化编排与监控](web-editor.md)
- [15 项技术取舍](technology-decisions.md)
- [11 个开发工作包](roadmap.md)
- [8 项 PoC、72 项系统测试](evaluation.md)
- [逐工作包开发指令](agent-instructions.md)
- [官方参考](references.md)
- [候选 JSON Schema](workflow.schema.json)
- [需求澄清、审批、多 Agent 开发](examples/development.yaml)
- [并行分析](examples/parallel-analysis.yaml)
- [循环澄清](examples/clarification.yaml)

## 使用方式
将 docs/phase7/ 复制到核心仓库 docs/，前端仓库保留相同专项设计及真实发布契约。确认 V0.6 已验收后，从 P7-01 开始，独立分支、小步提交、测试、经验沉淀、人工确认合并。

## 自主补充与限制
建议结构化 AST 而非任意图，显式有界循环，React Flow 仅作画布，WorkflowCoordinator 复用原 Scheduler/TaskCoordinator，agent 节点默认只读、开发写操作由 TaskGroup 执行，单 workspace，默认关闭，版本不可变，禁止自动发布 main。外部 Codex/Claude CLI、跨 repo、任意代码节点、递归 workflow 暂不支持。示例中的模型角色 revision ID 是占位，必须重新绑定。技术选型和指标待真实 PoC，未访问实际业务仓库、未运行 Agent/前端/服务测试。JSON Schema 仅定义结构，语义校验尚需实现。

## 后续路线更新（总体设计 V1.10）

V0.7 专项设计不变。后续新增 V0.8 外部 Agent 生态、V0.9 高级 Runtime 与可靠性、V1.0 正式发布。详见 [总体产品路线图](../roadmap/product-roadmap.md)。新路线仅覆盖历史远期版本表述，不覆盖既有工程状态。

统一设计包：前序设计见 [统一索引](../INDEX.md)。本阶段文档已位于对应目录，无需再次解压历史包。
