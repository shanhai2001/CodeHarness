# V0.4 技术取舍（待纳入主 ADR）

以下编号 P4-ADR 独立于原 ADR-001～026 及前阶段专项编号。P4-01 对照实际实现确认；任何冲突需用户批准，不能覆盖历史决策。

| 编号 | 选择 | 备选 / 不采用理由 | 代价与重审条件 |
|---|---|---|---|
| P4-ADR-01 | FastAPI + Uvicorn | Flask 同步适配成本；自研 HTTP 无价值 | ASGI 生命周期与版本兼容需验证 |
| 02 | REST + SSE | WebSocket 双向协议、重连复杂；轮询实时性差 | SSE 单向，交互用 REST；双向高频需求再评估 |
| 03 | 原生 SSE 优先 | sse-starlette 或 StreamingResponse 备选 | 锁定版本实测编码、断线、超时 |
| 04 | 单进程 supervisor + SQLite 持久化队列 | Celery/RQ/Redis 增加服务；FastAPI BackgroundTasks 非可靠调度 | 单槽吞吐有限，跨机器再重审 |
| 05 | CREATED 作为待调度状态 | 提前新增 QUEUED/PAUSED 会破坏契约 | 队列可视化有限，V0.6 再扩展 |
| 06 | DB 重放 + 通知唤醒 | 纯内存广播丢历史；外部消息队列过重 | 短周期查询有成本，基准测试 |
| 07 | 单数据目录单宿主、单 worker | 多 worker 与 Milvus Lite 本地锁冲突 | CLI 与服务不能同时直连同数据目录 |
| 08 | 本机 token + Host/Origin + workspace grant | OAuth/多用户 RBAC 超范围；裸回环无认证不安全 | 本机 token 持有者共享信任，远程必须重审 |
| 09 | 可选 API extra、CLI 双模式 | 强制 HTTP 会破坏独立 CLI | 两种客户端需做行为一致性测试 |
| 10 | OpenAPI + 事件 schema | 手写两套前后端类型易漂移 | CI 需维护契约差异检查 |
| 11 | 保守崩溃恢复 | 无证据自动重试可能重复副作用 | 部分 run 需人工核对，不能声称 exactly-once |
| 12 | 本地日志/指标 | 强制外部监控服务增加运维 | 规模增长后评估 OTel/Prometheus |

所有新增默认值均为实施建议，不是已测性能。V0.4 不改变 Mem0、Milvus Lite、LangGraph 和 V0.3 扩展机制的既有选型。技术依赖版本以 uv.lock 与 PoC 结果为准。
