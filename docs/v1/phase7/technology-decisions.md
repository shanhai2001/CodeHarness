# 技术取舍（候选 ADR，待基线验证）
| 编号 | 建议采用 | 备选与代价/复审条件 |
|---|---|---|
| P7-ADR-01 | 结构化 YAML/JSON AST | 任意图更自由但 join/循环恢复复杂；真实需求出现非结构化图再复审 |
| 02 | 原 LangGraph + WorkflowCoordinator | 直接编译动态 StateGraph 可复用条件边/循环，但跨独立 Run/TaskGroup、Git 和审批仍需业务 journal；PoC 比较，不再造模型执行器 |
| 03 | 复用 RunScheduler/TaskCoordinator | Temporal/Prefect/Argo 有成熟工作流能力但新增执行模型/服务；如分布式成为需求再评估 |
| 04 | React Flow | 自绘 canvas 或其他图编辑器；React Flow 降低交互成本，但结构映射需自主维护 |
| 05 | JSON Schema + Pydantic + safe YAML | 自研 parser 不必要；需补重复键/资源限制与语义校验 |
| 06 | 有限条件 AST | CEL/JSONLogic 可评估，首版小型白名单更易审计；条件需求扩大再引入成熟表达式库 |
| 07 | 显式有界 loop | 任意回边易无限循环；牺牲自由度换可恢复性 |
| 08 | 不可变 revision | 原地修改运行图导致恢复语义不一致；版本存储成本可控 |
| 09 | SQLite 增量 + intent | 不引入 Redis/PG；单写者及跨资源对账需测试 |
| 10 | agent 只读，写委托 TaskGroup | 普通节点直接写需新隔离机制；待 V0.6 能提供通用受控写 adapter 再扩展 |
| 11 | 结构化 Handoff/显式 bindings | 全局共享变量引发竞态；存在传参成本 |
| 12 | REST/SSE 复用 | WebSocket 新协议无必要；事件过期/多流需重放 |
| 13 | 人工问答节点与审批分离 | 普通布尔值不具权限语义；复用现有审批 |
| 14 | 单 workspace、单宿主 | 跨 repo/远程执行需要新授权与资源协调；留后续 |
| 15 | 内置模板、无外部 CLI | 与 V0.6 一致；外部 Codex/Claude CLI 需独立适配 ADR |

LangGraph 官方支持 conditional edges、Send、循环与 interrupt，但不自动解决外部副作用和跨业务实体恢复。P7-02 用模拟 child Service 验证直接 StateGraph 编译与持久化协调器方案，只有能保持既有单一状态权威和恢复契约才允许替换。React Flow 只负责可视化；后端结构化 DSL 决定执行。版本以真实 lockfile 和 PoC 为准，不宣称已经安装或兼容。
