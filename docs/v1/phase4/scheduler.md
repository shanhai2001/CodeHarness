# Run 调度、交互和取消

## 基本语义
沿用 CREATED/RUNNING/WAITING_USER/COMPLETED/FAILED/CANCELLED，不引入 QUEUED 或 PAUSED。CREATED 表示已接受但未开始；队列位置不是稳定契约。每 session 最多一个活跃 run，数据库部分唯一索引为最终约束。默认 max_running=1，max_pending=32（建议值），等待用户不占执行槽但仍占 session 活跃名额；等待期间不保留进程句柄或数据库事务。

```mermaid
stateDiagram-v2
 [*] --> CREATED
 CREATED --> RUNNING
 CREATED --> FAILED
 CREATED --> CANCELLED
 RUNNING --> WAITING_USER
 WAITING_USER --> RUNNING
 WAITING_USER --> FAILED
 WAITING_USER --> CANCELLED
 RUNNING --> COMPLETED
 RUNNING --> FAILED
 RUNNING --> CANCELLED
```

## 领取算法
- start：验证 session、workspace grant、配置及限额；同事务先查幂等键再插入 CREATED、保存输入与快照引用。请求哈希含规范化 body 与目标 ID，不含密钥；同键同内容返回已有 run，不重复占配额。不同内容 409。提交后 notify scheduler，返回 202，不等待模型。
- scheduler：以 created_at,id 排序扫描 CREATED 与已持久化回答且待消费的 WAITING_USER；在短事务中验证状态、租约、工作区、取消标记、容量；CAS 领取并递增 epoch，提交后启动受 supervisor 管理的 asyncio task。不得在 SQL 事务中执行模型或工具。
- 为避免 WAITING_USER 已答但状态仍等待产生重复领取：记录持久化 resume intent（优先复用 interaction answer 与现有消费标记），在同事务登记唯一领取，待 checkpoint 核对后消费；不得在 HTTP handler 中直接调用 graph.resume。
- 每个 job 由 supervisor 持有强引用；异常转统一错误，释放槽位，唤醒扫描；周期扫描（建议 1s）兜底。重启时按生命周期文档对账。队列满返回 429 和 Retry-After，重复已有请求仍返回原资源。

## 工作区与等待用户
运行结束释放工作区执行锁；WAITING_USER 释放执行槽，默认保留逻辑工作区预约，其他 workspace 可运行，同工作区其他 run 不执行（可排队）；避免等待期间代码变更导致审批失效。恢复前重新检查当前文件哈希、grant、capability snapshot、工具 schema 与参数哈希。等待超时默认不自动同意或删除；用户可以取消。预约状态从持久化 waiting runs 重建，重叠工作区在领取时拒绝。若实际锁模型无法安全支持该规则，P4-03 必须修正后再继续。

## 取消与竞态
cancel 接收成功不等于完成取消。CREATED 无副作用时可原子转 CANCELLED；WAITING_USER 原子撤销未消费回答/交互并禁止旧节点恢复（若已领取，走运行取消）；RUNNING 持久化 cancel_requested_at（候选字段），发取消信号，等待实际资源清理。完成与取消通过 CAS 决定合法唯一终态；已完成不改写，重复取消返回当前状态。未确认外部副作用时返回 FAILED/RECOVERY_REQUIRED 或沿用实际契约的诊断终态，不能宣称已安全取消。取消请求后不启动新工具，已发出的远程请求不保证撤销。

## 租约与故障
建议 lease=30s、heartbeat=10s；仅应用状态/事件写入检查 epoch。OS 锁仍是执行宿主排他基础。心跳失败暂停新副作用并尝试协作停机；不得凭过期时间自动接管可能还活着的进程。数据库 busy 重试仅限尚未发生外部操作的事务，有限退避。租约、心跳事件不进入公开高频事件流。单调时钟用于进程内超时，UTC 用于持久化时间。
