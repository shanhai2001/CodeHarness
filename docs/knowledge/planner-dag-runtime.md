# Planner DAG 运行约束

## 快照与 revision

- 每个 run 只有一份最新计划，保存在 `run_plans` 表的 `plan_data` 与 `revision` 中，不保存历史版本。
- 工具接收完整快照，Planner 先校验候选图，再在一个 SQLite 事务中比较 revision 并替换；校验或并发冲突失败时保留原计划。
- `PlanManager` 在每个运行实例内串行更新；数据库 revision 是跨实例的第二道保护。不能只依赖数据库写锁，否则旧快照可能覆盖新状态。

## 状态语义

- `ready`、`waiting`、`blocked` 是派生状态，不落库。按拓扑顺序一次计算：失败或取消会沿依赖链传播 `blocked`，blocked 优先于 waiting。
- `in_progress` 和 `completed` 任务的直接依赖必须全部完成。
- 正在执行的任务不能直接修改依赖；先将其恢复为 pending 且依赖不变，协调执行方停止后，再在后续更新中重规划。
- 只允许删除尚未执行的 pending 任务。已删除 ID 会持久化到 retirement 列表，避免后续重规划复用。

## 上下文与事件

- 模型上下文注入使用固定名称的 synthetic plan message，每次模型调用前删除旧块再写入最新快照；否则 LangGraph 的 `context_messages` 会累计重复计划。
- 计划是运行状态事实来源，事件用于实时 UI。Web 重连或历史刷新从 Run 状态/历史消息恢复最新计划；计划读取失败不能阻止普通会话历史加载。
- 持久化提交成功后才发布 `plan.updated`。事件推送失败不回滚计划。
