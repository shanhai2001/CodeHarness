# CodeHarness 工程知识索引

本目录记录开发过程中发现的问题、陷阱、技术决策和最佳实践。

## 模型能力

- [模型能力接入与分支前置依赖](model-capabilities-integration.md) - 前端和运行时依赖、配置与缓存触发策略
- [供应商配置、运行绑定与能力刷新](provider-management-runtime-binding.md) - 配置身份、凭据隔离、显式目录发现和未结束运行保护

## Web 前端

- [前后端拆仓与连接配置](repo-split-decoupling.md) - 运行时后端地址、CORS、同源模式、OpenAPI 快照与拆仓步骤
- [流式多轮调用的处理过程与回答分离](streaming-process-answer-separation.md) - `model.started` 轮次边界、过程步骤提交、取消保存部分输出与重复工具启动合并
- [浅色与深色主题](light-dark-theme.md) - 渲染前应用主题、浏览器持久化与固定 Tailwind 颜色的深色覆盖
- [嵌套原生 Dialog 的 Escape 与焦点](nested-dialog-escape-focus.md) - 阻止子弹窗关闭事件误触外层，并按真实触发入口恢复焦点
- [大量模型的选择菜单滚动](model-menu-overflow-scroll.md) - 弹出菜单需要限制高度并让选项区独立滚动
- [无项目会话与 SQLite 迁移](standalone-chat-migration.md) - 会话可不绑定工作空间时的持久化兼容
- [目录选择器请求路径](directory-picker-api.md) - 避免 API 前缀重复及异步目录请求乱序
- [Web 请求恢复机制](web-request-recovery.md) - 网络中断、持久回答、跨进程恢复与状态未知处理

## 记忆与上下文

- [长短期记忆实现约束](short-long-term-memory.md) - 压缩边界、工具结果转存、Mem0 staging 与作用域隔离

## Skills

- [Skills 运行时信任与资源访问](skills-runtime-resource-access.md) - 全局 ID 稳定性、`skill://` 资源提示与只读工具授权

## 子 Agent

- [子 Agent Worktree、审批与异步 Shell 清理](subagent-worktree-runtime.md) - 进程组强杀、保守清理、父图审批桥接与测试替身兼容

## Planner

- [Planner DAG 运行约束](planner-dag-runtime.md) - 快照 revision、派生状态、执行中依赖不可变、上下文去重与事件恢复

## 可观测性

- [MLflow 本地可观测性与中文监控 UI](mlflow-observability.md) - 公共查询层、摘要 tags、同端口挂载、属性白名单和进程清理

## 待补充

- Bug 和陷阱
- 复杂排查案例
- 技术调研结果
- 架构决策记录（ADR）

---

**如何记录**：
1. 遇到重要问题或做出关键决策时，创建新的 Markdown 文件
2. 文件名使用 kebab-case，例如 `tool-execution-idempotency.md`
3. 在此索引中添加一行链接和简短说明
4. 与代码修复/实现一起提交
