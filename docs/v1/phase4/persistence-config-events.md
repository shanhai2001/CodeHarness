# 数据库、配置与事件增量

## 数据设计
继续使用 app.db + checkpoints.db；SQLAlchemy 2.x、aiosqlite、Alembic；LangGraph 表和 Mem0/Milvus 文件不纳入业务迁移。实际 V0.3 数据结构由 P4-01 确认，禁止改写旧 migration。下表为候选最小增量，不是可直接执行的 DDL。

| 位置 | 字段/约束 |
|---|---|
| runs | cancel_requested_at nullable UTC；已有 lease_owner/until/epoch,next_sequence,request_hash 复用 |
| interactions 或既有 resume journal | resume intent/consumed marker、稳定 answer ID；唯一 interaction_id，原回答不覆写 |
| events | 复用 unique(run_id,sequence) 和唯一终态索引；未来裁剪水位 earliest_sequence（当前不裁剪不必新增） |
| workspace grant | 优先复用 V0.3 grant 存储；若不足再增加可信根授权记录 |

状态转换与关键事件同一事务；状态写入验证旧状态及 epoch。SQLite BEGIN IMMEDIATE 与 ORM 事务实际验证，所有连接 foreign_keys/busy_timeout，WAL 本地盘，关键记录 synchronous=FULL；检查实际 SQLite 版本和官方 WAL 修复要求。外部 I/O 不在事务中。迁移前备份并测试失败恢复，跨库不原子。备份停机同批 app、checkpoint、memory、artifacts，恢复对账；不单独复制正在写入的 db 文件。避免长 SSE 读事务导致 WAL 增长。

## 配置草案
```yaml
service:
  host: 127.0.0.1
  port: 8765
  allowed_origins: []
  token_ref: CODEHARNESS_SERVICE_TOKEN
  max_running: 1
  max_pending: 32
  max_subscribers: 32
  max_subscribers_per_run: 8
  heartbeat_seconds: 15
  lease_seconds: 30
  lease_renew_seconds: 10
  scan_interval_seconds: 1
  drain_seconds: 30
  max_body_bytes: 1048576
```
以上为建议默认值，P4-01/02 锁定配置；max_running 在 V0.4 固定为 1（不是可开启多 Agent 的开关），worker 固定 1；禁止 reload。CLI > 环境 > 已授权项目 > 全局 > 内置优先级保留，但 service/auth/host/grants 属可信全局或 CLI 层，项目配置不得覆盖。token_ref 只引用环境变量或受保护凭据，不是 token 明文。校验 lease_renew < lease，正数限额，回环 host 和明确允许 Origin。可选 extra `api` 包含 FastAPI/Uvicorn，测试使用 httpx/pytest 等锁定版本；CLI core 无 API 依赖也可正常安装运行。

## 事件与错误
沿用 AgentEvent schema 与 V0.2/3 新增类型，候选新增 `run.accepted`（CREATED）、`run.cancel.requested`（非终态）、`run.recovery.required`（终态前诊断）。先映射既有事件，必要时才新增，不能在唯一终态后追加普通执行事件。终态与状态原子写入；Service 分配 sequence，SSE 仅传输。健康和连接诊断使用结构化日志，不挤占 run 序列。错误优先复用 INVALID_REQUEST、CONFLICT、PERMISSION_DENIED、RECOVERY_REQUIRED、CANCELLED、UNSUPPORTED；建议 SERVICE_BUSY、SERVICE_NOT_READY、CURSOR_EXPIRED、AUTH_REQUIRED，统一映射 HTTP 与 CLI。关联 correlation_id/run_id/event_id；禁止泄漏私有 prompt、凭据与原始异常栈。
