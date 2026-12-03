# 多 Agent 调度、资源预算与状态机
## 状态
Run 沿用 CREATED/RUNNING/WAITING_USER/COMPLETED/FAILED/CANCELLED。Task 候选状态：PENDING、READY、RUNNING、WAITING_USER、VALIDATING、INTEGRATING、SUCCEEDED、FAILED、BLOCKED、CANCELLED。Task SUCCEEDED 表示代码或只读产物已按验收集成；Run COMPLETED 只表示该次执行完成。TaskGroup：PLANNING、WAITING_USER、EXECUTING、REVIEWING、READY_TO_MERGE、COMPLETED、FAILED、CANCELLED；COMPLETED 表示任务分支验收完成，不代表 main 已合并。publication_status 独立 NOT_REQUESTED/PENDING/PUBLISHED/STALE/FAILED。若用户明确要求 main 发布，结果同时展示发布状态，不能把未发布说成已发布。

## 调度算法
单宿主 asyncio；复用 V0.4 RunScheduler，新增 task ready queue 只是派生视图，持久化 Task/Attempt 才是真相。默认普通模式 1 槽，多 Agent 显式开启后 2 槽，建议上限 4（基线确认）。每轮按 group fairness、ready_at、id 排序；短事务检查依赖已集成、group 未取消、预算、worktree 独占、repo 写集冲突、资源限额与幂等键；CAS 领取 Task 并创建唯一 attempt/Run 或持久化 provisioning intent，再提交，事务外执行资源操作。重复扫描不重复领取。provisioning 成功后再启动 Run；未完成 intent 重启对账。调度器维护强引用与结构化取消，不用 HTTP 请求或 SSE 生命周期管理任务。

运行等待用户释放执行槽，保留 worktree 预约和已声明写集预约；不持有 SQL 事务。其他无冲突任务继续。Reviewer/Planner 同样占槽；Coordinator 不占槽；无可运行任务且有待回答时展示等待原因，不忙轮询。已有普通 Run 的 workspace 预约保持，只有同一经授权 TaskGroup 内受控 Worktree 可例外并行；其他 group 同 repo 默认互斥，路径别名通过 canonical git common dir 识别。避免一把 workspace 锁导致父子互锁。

## 预算及失败
建议 max_tasks=16、max_parallel=2、max_attempts=2、max_replans=2；模型 token/费用上限由用户配置，未知计费不伪造；按预留预算原子扣减，实际 usage 结算，超额停止启动新调用；模型 provider 限流按 endpoint/account 共享并发池。Shell、MCP、磁盘和时间另设限额；无 OS 沙箱时资源上限不宣称硬隔离。模型失败仅在安全读或未发生副作用时有界退避；独立任务失败不必立即取消其他独立任务，依赖任务 BLOCKED，默认暂停最终集成，用户决定修复/取消。失败任务不能被跳过后宣称整体成功。

取消 group 先持久化 cancel intent，停止新领取，逐个取消活动 Run、撤销待审批、清理确认可清理资源；未知工具结果保持诊断，不能宣称全部已取消。等待/恢复、取消/完成、计划变更/领取都使用 revision+CAS；每个实体终态只写一次。运行中禁止改变已冻结角色或扩大并发权限。
