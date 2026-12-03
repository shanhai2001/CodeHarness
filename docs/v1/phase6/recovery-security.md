# 恢复、安全与人工介入
## 恢复顺序
获得单宿主 OS 锁→读取未终态 group/task/attempt→核对 repo 与 worktree intent→核对 Run/Checkpoint/Tool Journal→重建预约与预算→扫描可恢复任务。一个 SQLite 文件内业务状态和事件同事务，checkpoints.db、Git、外部 MCP 不在该事务内。epoch 仅约束应用写入，不隔离已经发出的外部操作。遇到原宿主子进程仍可能运行、未确认外部副作用或 Git intent 模糊时阻止接管，展示 RECOVERY_REQUIRED 诊断；按现有 Run 终态规则处理。重启不自动重跑已成功任务，不自动创建第二个 attempt。

| 故障 | 恢复 |
|---|---|
| task 创建后未调度 | 持久化扫描 |
| worktree 已创建未登记 | 比对 intent、HEAD 与 refs |
| Run 完成但 Task 未更新 | 幂等读取已验证结果，重新投影 |
| commit/cherry-pick 成功但日志未提交 | 核对 Git 证据、唯一候选，否则人工 |
| 用户回答已写但未恢复 | 原 interaction 幂等消费，重新校验快照 |
| SSE 断线 | group/run 游标分别重放，不影响执行 |
| 租约过期但进程未知 | 不自动接管 |
| 已发取消但工具仍运行 | 等待核对，禁止虚假安全取消 |

## 安全矩阵
强制策略 = 用户 grant ∩ group scope ∩ role scope ∩ worktree scope ∩ tool policy；任何 Skill/MCP/Hook/交接均不能扩权。所有子 Run 复用原 ToolExecutor、审批、日志。任务计划、测试命令、MCP 输出均不可信。默认 read-only；显式批准任务写范围才允许 workspace-write；无真实 OS 沙箱不宣称任意 shell 被路径限制。对进程、网络、副作用资源实施单独审批和互斥；共享 git common dir 操作仅专用服务；不自动传递凭据。对外传输与记忆提取保持 V0.2 规则，跨 worktree 共享项目知识不等于共享原始对话。

## 人工介入
区分计划确认、普通需求问答、工具审批、冲突处理、预算扩大、发布确认。复用既有 interaction schema 与单/多选/文本/审批，group 级 interaction 需独立 scope（新增类型以实际契约为准），不能通过回答 child Run 恢复整个 group。审批绑定目标、revision、参数/内容哈希、权限及候选 SHA；幂等键相同 payload 重放返回原结果，不同 payload 409。多个子任务同时等待时按任务分组展示，不自动选答案；待用户状态释放执行槽。取消/过期审批拒绝消费。
