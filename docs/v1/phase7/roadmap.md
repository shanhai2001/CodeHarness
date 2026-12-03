# V0.7 开发路线

按工作包串行，依赖前包已验收且经用户确认合并后的稳定 SHA。禁止在 main 开发、自动 push/merge/rebase/stash、覆盖用户改动。独立任务分支复用；core/web 分别验收和合并，契约版本绑定。安全从功能首次实现即生效，不能等 P7-07。

## P7-01 V0.6 基线审查
- 仓库：core + web；分支：`chore/P7-01-baseline`
- 前置：无，V0.6 已验收
- 实施：核对真实 Service/TaskCoordinator/RunScheduler/interaction/数据库/前端契约；记录 SHA、锁、预算、权限和性能基线；冻结样例及 PoC 方案。
- 交付：基线报告、契约清单。
- 验收：提供真实契约 hash、缺口清单、基准和阻塞项；未验收停止。

## P7-02 工作流技术 PoC
- 仓库：core + web；分支：`experiment/P7-02-workflow-poc`
- 前置：P7-01
- 实施：比较 LangGraph 编译与持久协调器、结构化 DSL、React Flow AST 往返；验证子实体幂等及交互 scope。
- 交付：PoC fixtures、ADR。
- 验收：8 项 PoC 有可复现实验记录；架构决策与风险经确认。

## P7-03 定义、校验与版本
- 仓库：core；分支：`feat/P7-03-workflow-definition`
- 前置：P7-02
- 实施：实现 DTO/schema、YAML 安全解析、语义校验、catalog、draft/publish/hash/归档。
- 交付：Definition Repository、迁移、单测。
- 验收：拒绝非法类型/未来引用/无界循环；版本不可变、并发编辑冲突正确。

## P7-04 持久化执行与串行节点
- 仓库：core；分支：`feat/P7-04-workflow-coordinator`
- 前置：P7-03
- 实施：实现 WorkflowRun、NodeExecution、attempt、intent、状态推进、agent/task_group adapters；复用现有 Service。
- 交付：协调器、SQLite 迁移、适配测试。
- 验收：串行示例真实执行；无父子锁死；子实体幂等；TaskGroup 验收才算成功。

## P7-05 并行、条件与循环
- 仓库：core；分支：`feat/P7-05-workflow-control-flow`
- 前置：P7-04
- 实施：实现结构控制节点、数据流、分支合流、轮次 key、预算与调度公平。
- 交付：控制流测试、预算记录。
- 验收：未选分支零执行；循环上限生效；并行共享原槽位；依赖失败阻塞。

## P7-06 人工介入与需求澄清
- 仓库：core；分支：`feat/P7-06-workflow-interactions`
- 前置：P7-05
- 实施：复用 interaction，增加 workflow scope、问答审批、循环续接、角色快照与拒绝路径。
- 交付：交互 DTO、恢复测试。
- 验收：单/多选/文本/审批；多轮澄清真实恢复；旧回答不可消费。

## P7-07 恢复、安全与取消
- 仓库：core；分支：`feat/P7-07-workflow-recovery`
- 前置：P7-06
- 实施：故障注入、intent 对账、取消竞争、Git/预算/权限校验、未知副作用阻断。
- 交付：故障矩阵、审计证据。
- 验收：所有关键故障正确恢复或明确阻断；无未授权执行、无虚假终态。

## P7-08 API、SSE 与 CLI
- 仓库：core；分支：`feat/P7-08-workflow-api-cli`
- 前置：P7-07
- 实施：实现 REST、OpenAPI、SSE 重放、CLI 导入/发布/执行/观察/取消。
- 交付：契约、fixtures、CLI 文档。
- 验收：真实 API 端到端；断线不取消；旧客户端回归。

## P7-09 可视化工作流编辑器
- 仓库：web；分支：`feat/P7-09-workflow-editor`
- 前置：P7-08
- 实施：React Flow、AST editor、属性/条件/角色、导入导出、保存冲突、模板。
- 交付：编辑器与组件测试。
- 验收：画布与 YAML 往返语义一致；非法连线拒绝；发布版本真实。

## P7-10 运行监控与人工中心
- 仓库：web；分支：`feat/P7-10-workflow-monitor`
- 前置：P7-09
- 实施：运行图、轮次/attempt、子 Run/Group 跳转、SSE、人工中心、预算/错误/取消。
- 交付：监控页面、E2E。
- 验收：真实 core 联调；重连去重；旧版本只读；审批正确路由。

## P7-11 系统验收与双仓发布
- 仓库：core + web；分支：`test/P7-11-workflow-validation`
- 前置：P7-10
- 实施：执行全部矩阵、三种模板真实运行、兼容/迁移/安全/性能验证。
- 交付：发布报告、复现脚本、STATUS。
- 验收：所有硬门禁通过；报告实际数据、SHA/hash/限制；人工确认合并。

```mermaid
flowchart TD
 P701[P7-01 V0.6 基线审查] --> P702
 P702[P7-02 工作流技术 PoC] --> P703
 P703[P7-03 定义、校验与版本] --> P704
 P704[P7-04 持久化执行与串行节点] --> P705
 P705[P7-05 并行、条件与循环] --> P706
 P706[P7-06 人工介入与需求澄清] --> P707
 P707[P7-07 恢复、安全与取消] --> P708
 P708[P7-08 API、SSE 与 CLI] --> P709
 P709[P7-09 可视化工作流编辑器] --> P710
 P710[P7-10 运行监控与人工中心] --> P711
 P711[P7-11 系统验收与双仓发布]
```

## 后续阶段

V0.7 验收后进入 V0.8 外部 Agent 生态，随后 V0.9 高级 Runtime 与可靠性、V1.0 正式发布。详见 [总体产品路线图](../roadmap/product-roadmap.md)。不增加 P7 工作包。
