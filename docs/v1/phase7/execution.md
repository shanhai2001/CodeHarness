# 工作流执行语义与节点适配
## 状态与推进
WorkflowRun: CREATED/RUNNING/WAITING_USER/COMPLETED/FAILED/CANCELLED。NodeExecution: PENDING/READY/RUNNING/WAITING_USER/SUCCEEDED/FAILED/SKIPPED/CANCELLED/BLOCKED。控制节点状态由子节点归并；等待用户仅当无活动可推进节点时显示全局 WAITING_USER，否则 RUNNING 并单独显示待答数。取消 intent 独立字段，仍有未知副作用时不能宣告 CANCELLED。COMPLETED 表示定义的所有选中路径成功，绝不等于 main 已发布。状态转换 CAS、终态唯一。

执行实例 key = workflow_run_id + node_id + iteration_path（有序外层 loop id/轮次）; attempt 单独递增。父块逐步生成子实例，唯一约束防止重复。sequence 从第一个到最后一个，失败阻塞剩余；parallel 原子生成所有分支实例，共用原调度器，默认 all_success，无隐式共享写入；if 判定一次、记录证据与选中分支，另一侧标记 SKIPPED（可用块级投影，避免展开所有未选节点）；loop 每轮结束后持久化 until 结果，true 完成，false 且未达上限推进下一轮，否则 FAILED/LOOP_LIMIT。retry 与 loop 独立计数；不得在失败后伪造条件成功。loop 可嵌套但受全局节点/时间/Token预算限制。条件判定、子实例创建、状态/事件在同一 SQLite 事务中完成；禁止长事务包围网络或 Git。

伪代码：
```python
async def tick(workflow_id):
    # short transaction: validate ownership/version, reconcile known child results,
    # advance deterministic blocks, reserve leaf intents and budget
    intents = await repo.advance(workflow_id)
    for intent in intents:
        await dispatcher.submit_or_reconcile(intent)  # outside transaction
```
提交子 Run/TaskGroup 使用稳定幂等键，记录 launch intent 后调用现有 Service；子实体创建事务应持久化 correlation 与唯一键，重启先查询再补发；仅在已证明未创建时允许重发。已完成子 Run 结果经过输出 schema 和 artifact 授权后归并；TaskGroup 只有完整验收通过才成功，不能把 child Run COMPLETED 当 TaskGroup 成功。没有自动发布 main 的节点。

## 节点行为
| 类型 | 行为/成功条件 |
|---|---|
| agent | 显式冻结角色/model/reasoning/tools，调用现有 AgentService，结构化输出验证；只读默认，写节点须通过受控任务执行路径 |
| task_group | 由 V0.6 负责拆分、计划审批、Worktree、集成测试；返回验收 SHA 与结果，不触发 main 发布 |
| ask_user | 独立 interaction，单选/多选/文本；回答有效才成功 |
| approval | 独立审批，拒绝输出 approved=false；不等于工具/发布授权，强制审批仍需原流程 |
| sequence/parallel/if/loop | 确定性控制，无模型调用 |

首版 agent 节点只支持 read-only；开发写操作委托 task_group，避免为普通 Agent 节点另造 Worktree 和集成协议。Test/Review 节点可采用只读 Agent 分析已授权测试证据；实际测试命令由 V0.6 受控执行器运行。多个 task_group 对同一 repo 默认串行，只有 V0.6 组内受控子任务并行。前置 task_group 的验收 SHA 作为后续同 repo group 的显式基线，保留已验收成果；不能从旧 main 重新开始。跨 repo 并行需要分别授权；首版 WorkflowRun 仅一个 workspace，保留未来扩展。

## 多轮需求澄清与开发返工
loop 可包含需求分析 Agent、ask_user、需求复核 Agent；复核输出 complete boolean，until 判断该值。每次问答独立 interaction，用户可以选择停止/取消。默认每轮 Agent 独立 Run/thread；可选 `continuity` 仅允许同一 loop 内同一 agent node 的顺序迭代复用其独立 Session/thread（一次仅一个活跃 Run，旧 Run 终态且权限快照相同）；历史由 ContextBuilder 压缩，不跨角色共享。上一轮用户回答通过授权 Handoff/同一节点连续会话读取；不同节点使用显式本轮 bindings。返工 loop 中新 TaskGroup 必须基于上一轮已验收 SHA；失败或未知副作用先核对，不能用循环掩盖。用户拒绝计划或预算不足应显式停止/分支，不自动继续危险操作。

示例中 review/evidence 必须获得与 accepted_sha 绑定的只读快照及 report 授权，不读用户 main 或尚未集成的目录。报告摘要不是发布门禁；V0.6 真实测试与审查仍是 TaskGroup 成功前置条件。用户拒绝 confirm 后流程可以正常结束，但结果明确为“未执行开发”，不能标为开发验收通过。
