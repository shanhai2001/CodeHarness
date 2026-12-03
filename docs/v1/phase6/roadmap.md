# V0.6 开发路线与工作包
串行实施；前置验收并经用户确认合并后，从含前置成果的稳定基线创建分支。不得直接在 main 开发，不得自动 push/merge/rebase/stash/覆盖用户改动。P6-03 与 P6-04 可独立，但默认仍串行。P6-11 两仓分别建分支。每包增量提交、测试、经验沉淀、STATUS 更新，提交 SHA 与验收/合并状态分开记录。
## P6-01 V0.5 基线审查
- 分支：`chore/P6-01-baseline`（core/web）
- 前置：无（V0.5 已验收）
- 实施：核对实际源码、schema、OpenAPI、角色定义、锁、memory/MCP 与测试；冻结 SHA、硬件、单 Agent benchmark；设计缺口与 PoC 计划。
- 验收：真实契约 hash、基线报告、风险和阻塞清单；未验收则停止。
## P6-02 任务领域与持久化
- 分支：`feat/P6-02-task-contracts`（core）
- 前置：P6-01
- 实施：TaskGroup/Task/Attempt/PlanRevision、Repository、迁移、状态转换及事件。
- 验收：旧 DB 升级完整；CAS 与唯一约束、非法状态/跨组依赖拒绝。
## P6-03 需求分析与自动任务拆分
- 分支：`feat/P6-03-planner`（core）
- 前置：P6-02
- 实施：角色 binding、结构化计划、DAG 校验、路径风险、计划审查与人工确认、有界重规划。
- 验收：循环/越权/无效依赖拒绝；20 个样本冻结；未确认计划不执行写操作。
## P6-04 Worktree 与资源管理
- 分支：`feat/P6-04-worktree`（core）
- 前置：P6-02
- 实施：Git PoC、repo identity、生成分支、受控创建、intent 对账、权限与清理。
- 验收：临时仓库并行独立路径；dirty 原仓不变；崩溃恢复、未知资源人工核对。
## P6-05 子 Agent Runtime 与交接
- 分支：`feat/P6-05-child-runtime`（core）
- 前置：P6-03、P6-04
- 实施：复用 AgentService/StateGraph，独立 session/thread、角色模型/工具、Handoff、Memory/MCP 隔离。
- 验收：两个角色配置真实生效；上下文不泄漏；checkpoint 并发与恢复通过。
## P6-06 有界并行调度
- 分支：`feat/P6-06-parallel-scheduler`（core）
- 前置：P6-05
- 实施：扩展现有 scheduler、资源锁、预算、DAG ready、失败/取消、等待用户释放槽位。
- 验收：两个无冲突任务重叠执行；同路径互斥；预算不超配；无重复领取及父子死锁。
## P6-07 代码集成、审查与测试
- 分支：`feat/P6-07-integration`（core）
- 前置：P6-06
- 实施：专用 integration branch、受控 cherry-pick、冲突处置、验证 SHA、发布审批。
- 验收：真实 Git 集成成功；冲突不改 main；测试失败阻止发布；过期审批拒绝。
## P6-08 多任务恢复与安全
- 分支：`feat/P6-08-task-recovery`（core）
- 前置：P6-07
- 实施：跨 DB/Git/Checkpoint 对账、故障注入、审批绑定、权限矩阵、资源回收。
- 验收：全部关键崩溃点正确恢复或显式阻断；无盲目重试及跨 workspace 写入。
## P6-09 API、SSE 与 CLI
- 分支：`feat/P6-09-task-api-cli`（core）
- 前置：P6-08
- 实施：group endpoints、事件重放、CLI 命令、OpenAPI 与 schema 生成。
- 验收：真实服务支持创建/确认/恢复/取消/查询；断线不取消；旧 API 回归通过。
## P6-10 Web 多 Agent 工作台
- 分支：`feat/P6-10-multi-agent-web`（web）
- 前置：P6-09
- 实施：任务树/DAG 只读、角色选择、子 Run 详情、待确认、集成 Diff、发布 UI。
- 验收：真实 core 联调；多流去重与重连；拒绝审批无副作用；旧聊天正常。
## P6-11 系统测试与发布验收
- 分支：`test/P6-11-multi-agent-validation`（core + web）
- 前置：P6-10
- 实施：冻结 benchmark、运行 PoC 与全部矩阵、对比单 Agent/串行/并行、双仓发布记录。
- 验收：所有强制测试通过；真实结果、SHA、契约 hash、剩余风险与人工合并状态。
## 依赖图
```mermaid
flowchart TD
 A[P6-01] --> B[P6-02]
 B --> C[P6-03]
 B --> D[P6-04]
 C --> E[P6-05]
 D --> E
 E --> F[P6-06]
 F --> G[P6-07]
 G --> H[P6-08]
 H --> I[P6-09]
 I --> J[P6-10]
 J --> K[P6-11]
```
