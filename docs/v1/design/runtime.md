# Runtime 与恢复设计

## 执行图

```mermaid
flowchart TD
  A[Initialize run] --> B[Build context and budget]
  B --> C[Call model]
  C --> D{Complete tool calls?}
  D -->|No| Z[Finalize]
  D -->|Yes| E[Select next tool]
  E --> F[Validate and authorize]
  F -->|Denied| J[Append tool result]
  F -->|Ask or approval| G[Interrupt node]
  G -->|Answer to AskUser| J
  G -->|Approved| H[Revalidate authorization]
  G -->|Denied| J
  F -->|Allowed| H
  H --> I[Execute and record]
  I --> J
  J --> K{More pending calls?}
  K -->|Yes| E
  K -->|No| B
  Z --> L[END]
```

V0.1 串行处理模型返回的工具调用，维持 tool_call_id 与结果一一对应；未来并行调度需要声明资源冲突规则。每个节点只做单一职责，审批与副作用执行分离。模型结束原因须区分正常完成、输出截断、错误；不可一律标记成功。全局预算、取消信号和超时在循环及工具边界检查。

## 状态模型

LangGraph 私有状态包含结构化消息、pending_calls、tool_cursor、pending_interaction、context_snapshot（P1-09，list 类型）、summary（未来）、iteration、usage、run_id、session_id、workspace_id、schema_version。每轮新 run 重置轮次预算与 pending 状态，保留会话历史。不得把数据库连接、模型对象、进程句柄或密钥持久化到 graph state。context_snapshot 在首次收集后持久化为 list[dict]，恢复时复用，不重复调用 ContextProvider；详见 ADR-030。

应用 RunStatus：CREATED、RUNNING、WAITING_USER、COMPLETED、FAILED、CANCELLED；远期 QUEUED、PAUSED。合法转换：CREATED→RUNNING/FAILED/CANCELLED；RUNNING→WAITING_USER/COMPLETED/FAILED/CANCELLED；WAITING_USER→RUNNING/FAILED/CANCELLED。终态不可继续执行；新任务创建新 run。

## AskUser

`ask_user` 的交互节点调用 LangGraph interrupt；同一 thread 使用 Command(resume=...)。请求 payload 含 interaction_id、kind、question、options、answer_schema。服务层验证回答并检查状态与幂等键；节点恢复后验证答案及批准范围。审批绑定具体工具参数哈希、工作空间、run；修改参数后重新授权。审批前不产生文件或命令副作用。非交互 CLI 遇到交互时返回等待状态和 run_id，不阻塞。

## 持久化与副作用

应用 SQLite 表以 docs/database/schema.sql 为准（含 agent_definitions、artifacts 与迁移记录）；LangGraph Checkpointer 使用框架管理的表。V0.1 采用同一数据目录下两个数据库文件，应用记录与 checkpoint 无跨库原子事务保证。使用稳定 ID 和启动时对账修复投影。应用历史是 UI 查询来源；checkpoint 是 graph 恢复来源；外部实际文件是文件状态来源。

工具记录状态 PREPARED → RUNNING → SUCCEEDED/FAILED，崩溃时 RUNNING 转为 UNKNOWN 待核对。执行之前持久化记录；成功结果先写记录再交回图；恢复时同 execution_id 的已完成结果直接复用。ID 可由 run_id + tool_call_id 生成，参数哈希不符时停止。读取可按策略重试；写入采用预期内容/哈希、原子替换及结果核对；无法确认的 Shell 命令禁止自动重试。无法保证外部操作 exactly-once。

进程重启检查过期 run 租约，结合 checkpoint 与工具记录确认状态；不把遗留 RUNNING 当作活跃任务。V0.1 确保等待用户恢复，非等待点崩溃至少给出可诊断的状态，不能承诺任意点无损恢复。

P1-09 增量：模型节点准备工具调用后、持久化检查点前，通过 checkpoint_guard 审查 proposed_state（含 iteration、history、pending、seen、context_snapshot）。guard 使用严格 `is True` 检查（非布尔真值和异常均视为拒绝）。拒绝时在工具节点执行前记录所有 prepared calls 的 DENIED 审计（通过 DurableToolExecutor.record_audit 控制端口），仅含安全元数据（event_id、occurred_at、run_id、workspace_id、call_id_hash、tool_name、tool_version、argument_hash、stage），不含原始参数。遇到 AuditUnavailable 时设置失败标记但继续尝试后续记录，全部尝试后若有失败则返回 AUDIT_UNAVAILABLE；所有审计成功后返回 PERSISTENCE_FAILED。已发送的审计记录可能已部分写入且不回滚，所有工具调用均不派发。工具节点不执行，不产生副作用。guard 异常被捕获（CancelledError 除外）并视为拒绝，不输出异常内容防止敏感信息泄漏。外部取消在审计过程中正常传播。该机制确保含凭据的工具参数在持久化前被拒绝，同时保留审计记录供事后分析。bindings 字典缺失时（首次 prepare_call 未完成）视为审计系统故障返回 AUDIT_UNAVAILABLE，不静默跳过审计。

## Context 与模型调用

P1-09 在 context_snapshot 为 None 时调用 ContextProvider 收集上下文项，经 context_data_guard（同步 bool 函数）审计后快照持久化为 list[dict]；后续迭代或恢复时复用快照，不重复调用 providers。恢复场景（_is_recovery=True）下快照缺失时保守拒绝 PERSISTENCE_FAILED。先组装结构化消息、context items 再预算；工具 schema、输出预留和供应商格式开销计入预算。保留成对 tool call/result 和系统策略。第一版超过预算时给出明确错误及继续策略，不静默删除必需内容；后续引入 compaction 策略。原始消息历史独立保留。模型网络错误按有限次数退避重试，仅在尚未执行工具时自动重试模型调用；流式重试需明确标识以避免客户端重复渲染。ContextProvider 集成详见 ADR-030。

## P1-06 单次执行边界

当前执行图在可信组合根提供的模型和单次工具执行器生命周期内运行，图状态只含 JSON 结构消息、调用和控制字段，不包含客户端或凭据引用。每轮在执行前校验整批工具调用及 run 内 ID 唯一性，然后按单调用图节点串行调用统一工具执行器，以便持久图在调用间形成检查点边界。工具拒绝和已知失败作为配对的工具结果返回模型；审批等待无副作用地停止，当前不提供恢复。工具状态未知、审计不可用或后置 Hook 阻断时停止，不自动重试。

迭代次数、上下文和单调时间受限；模型截断、错误、超限、取消及未知副作用分别报告。取消继续传播，调用方可查询取消结果；忽略取消的协程在一秒清理窗口后标记 `cleanup_unconfirmed`，执行图禁止其启动新工具，资源所有者必须调用 `aclose` 并在无法确认结束时报告。Runtime 仅产生未编号的事件意图，由后续 Service 统一分配公共事件序号。事件意图仅含受控状态信息，`tool.started` 表示准备调用统一执行器，不证明授权通过或副作用已发生；调用 ID 经可信脱敏器处理。最终文本经可信脱敏器；默认禁用继承的 LangSmith 外部追踪。P1-06 不配置 checkpointer，也不承诺进程重启恢复。

## P1-07 租约增量

业务库以 SQLite 数据库时间原子获取和续租 run 租约，每次获取递增 epoch；续租及受保护更新须匹配当前 owner、epoch 和未过期时间。RUNNING 或 UNKNOWN 工具记录阻止其他执行者获取租约；仅对观察到的过期 epoch 将 RUNNING 标记 UNKNOWN。数据库时间依赖系统墙钟，租约过期不能证明旧进程或外部操作已停止，检查后到实际调用间也不具原子性；该窗口必须保持阻断并核对。工具执行记录仓储在短事务中检查有效租约和工作空间绑定，以规范参数与摘要区分重放及冲突；结果写入前须经过可信数据门控。已完成结果可复用，RUNNING/UNKNOWN 不重试。持久执行适配器在统一执行器派发前重新检查租约与绑定，复用完成结果前再次授权和审计；Hook 修改后的有效参数在派发前受租约和可信数据门控并持久化，结果复用时必须重新授权且与已保存的实际参数一致。业务交互和受测真实进程重启对账已接入；UNKNOWN 仍须可信人员核对，尚无产品化核对入口。

## P1-07 AskUser 增量

受保护的持久运行图通过统一工具注册、策略、审计和持久记录处理 `ask_user`；单选、多选和文本的答案在业务库写入前及图节点恢复后分别校验。图采用同步检查点提交，每个工具调用位于独立节点；等待节点在 `interrupt` 前不执行工具副作用。等待服务先核对业务记录与真实检查点，再原子发布等待状态和事件；恢复前校验作用域、记录、租约与当前检查点，原子记录 RUNNING 和恢复事件后交回图。RUNNING/UNKNOWN 工具记录阻止恢复。受测三进程场景覆盖答案落库、RUNNING 投影后退出及新进程继续；失败节点、缺失或不一致检查点仍停止核对。审批同意绑定 run、workspace、工具、版本、调用及参数摘要，派发和结果复用前验证持久答案、租约和当前策略；拒绝不执行。运行时可通过 Service 发布器在工具派发前保存事件，最终消息、消息完成事件和终态可在同一业务事务提交；Service 已持有运行任务、工作空间校验、租约续期、事件订阅与等待点取消，并可对已保存的等待检查点补齐投影；工具调用及结果消息与对应事件原子保存，下一轮只读取已完成运行的完整历史，不静默截断；取消后的下一运行使用新线程保留旧检查点且禁止旧中断复活。仅当运行仍为 RUNNING、检查点停在无错误的工具节点且持久结果身份完整匹配时，允许重新授权并复用结果；真实进程强制退出测试验证副作用不重复，UNKNOWN 和参数冲突阻止恢复。Service 启动时在进程锁内扫描本工作空间过期租约，将观察到的旧 epoch 的 RUNNING 工具记录标记 UNKNOWN；运行查询核对持久检查点并报告恢复需求与未知副作用；检查点缺失或待处理写入含错误/恢复输入时不再声称等待点可安全恢复。测试覆盖范围及未验证的平台限制见当前进度和测试策略。

Service 最多保留 4096 个运行任务引用；容量不足时清除已结束任务引用，活动任务不被驱逐，仍满则在申请新租约前拒绝。`wait_run` 对仍保留的任务传播其异常；清除后查询持久运行状态及恢复诊断，不能依赖进程内异常长期保存。

同一会话的新运行在 SQLite 写事务中按已有运行的最大创建时间生成严格递增的排序时间；时钟回拨或时间戳相同时向前推进，保证历史和取消后线程切换依据一致。该排序时间可能略晚于系统时钟，不作为可信物理时间。格式损坏的已有时间导致创建失败。

新运行或恢复任务调用运行时之前取消时，可信工厂退出后在租约栅栏下按当前状态写入取消终态；进入图后仍需运行时确认清理，不能把未确认的副作用视为已撤销。

新运行在启动图之前的所有权与检查点预检被取消时，运行时记录没有工具副作用的取消结果，由 Service 写入终态。

启动事件保存期间取消时，若事件发布资源已确认停止且尚未创建图任务，Service 可安全写入取消终态；清理未确认时保守停止。

新运行或恢复任务尚未进入协程时取消或关闭服务，Service 在持有租约时根据持久状态记录取消终态；该判断与取消操作之间不让出事件循环。

等待恢复与已完成工具结果恢复在图任务启动前被取消时，运行时记录无新工具副作用的取消结果；Service 仍须成功清理资源并通过租约栅栏才写入终态。

同一工作空间存在 UNKNOWN 或已失效租约下的 RUNNING 工具记录时，新运行创建及现有运行的新工具派发均保守拒绝；完成结果的受授权复用仍可进行。此检查不撤销已开始的操作，检查与外部调用间仍有非原子窗口，须由可信人员核对未知结果。

P1-08 流式输出由可信组合根提供逐响应流式过滤器；运行时仅发布过滤后的 delta，并在每个片段写入前应用完整输出过滤器复核。已知凭据跨分片保留足够前瞻再替换；未配置流式过滤器时不发布 delta。发布失败停止运行，未知凭据无法保证识别。
