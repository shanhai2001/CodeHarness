# 调度、取消、恢复及资源
WorkflowCoordinator 仅调度叶节点的业务生命周期，复用 V0.4/0.6 RunScheduler、TaskCoordinator、预算及锁。独立 CLI 前台可持有宿主，退出不承诺继续；服务模式 SSE/页面断开不取消。默认 workflow.enabled=false，显式开启；同数据目录单执行宿主；不启动多 Uvicorn worker。全局真实 Run 槽位共享（普通 1，多 Agent 默认 2，上限建议 4）；workflow 局部 max_parallel 限制活动叶节点数量，不替代全局槽位。等待用户叶节点释放活动计算槽，但保留必要 repo/worktree 预约；组/协调器不占 Run 槽位。调度按公平轮转、ready_at、id，短事务 CAS；防止某个 loop 独占执行器。全局预算层级 reservation -> workflow -> child group/run，实际 usage 幂等结算，未知费用显示未知；禁止父子重复计费。预算耗尽停止新调用，现有操作安全收敛，需用户批准才增加可变预算并记录审计。

默认建议：定义 64 节点、嵌套 4、单 loop 5 次（硬上限 10）、全 workflow 256 个叶节点实例、并行 2、每叶最多 2 attempts；必须有运行时总预算/截止策略，人工等待单独计算，不无限自动循环。最坏展开：sequence 求和、parallel 求和、if 取 max、loop 次数乘 body；检查乘积与 retry 上限。P7-01 按负载校准。deadline/取消不保证外部副作用撤销。

## 故障恢复顺序
单宿主 OS lock -> 校验版本与权限快照 -> 重放业务状态/intent -> 查询 child Run/TaskGroup 与 checkpoints/tool journal/Git -> 对账预算/预约 -> 恢复可推进节点。业务 DB 与 checkpoints.db/Git 不原子；不承诺 exactly-once 外部操作。epoch 只能拒绝旧应用写入，不能围栏未知外部进程。所有外部未知结果阻断推进，显示 RECOVERY_REQUIRED；保留原证据，人工核实后以明确授权继续。若无法确认则 FAILED（诊断保留）。

| 崩溃点 | 策略 |
|---|---|
| 发布已写未响应 | 幂等返回同 revision |
| workflow 已创建未推进 | 扫描 CREATED |
| launch intent 写入未提交 child | 查询 correlation，确认未创建再提交 |
| child 完成未归并 | 读取真实终态，幂等校验输出 |
| 分支选中后崩溃 | 持久化 decision，不重评 |
| loop 轮次推进中 | 唯一 iteration key + 事务，不重复轮 |
| 回答写入但未恢复 | 幂等消费，重新校验审批绑定 |
| Git 或工具副作用未知 | 不重试，按 V0.6 对账 |
| 服务关停 | 停止领取，等待安全点，持久化未完成状态 |

取消：先写 intent + 事件，禁止新子节点，级联请求取消 child Run/TaskGroup，关闭未消费 interaction，等待实际收敛；已完成成果不自动回滚/删除。取消与正常完成 CAS 唯一终态。parallel 分支失败后默认停止新分支领取、允许活动分支安全结束或经授权取消；后继阻塞。只读、已证实无副作用的失败可以有界重试；写任务重试由 TaskCoordinator 决定。Workflow 不得重新提交已成功或未知结果的子任务。运行中编辑草稿无效，不支持任意节点跳过或从任意位置重跑；新执行引用历史仅经显式导入证据与重新验证。
