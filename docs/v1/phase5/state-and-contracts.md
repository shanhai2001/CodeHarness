# 状态管理与前后端契约

## 技术结构
React + TS strict + Vite SPA；React Router 路由；TanStack Query 管理 REST 数据；React useReducer + Context（按连接/Run 分区）管理流事件投影，必要时才引入 Zustand。表单用 React Hook Form（复杂交互确有收益时）或原生受控输入；AJV 2020 校验后端 JSON Schema，不重复定义服务端约束。REST 使用 openapi-typescript 生成类型，openapi-fetch 客户端优先验证。类型生成不是运行时验证。

| 数据 | 唯一归属 | 生命周期 |
|---|---|---|
| 工作区、会话、历史、Run 快照 | Query cache / server | key 含 connectionEpoch 与资源 ID |
| 流增量、tool 卡、交互事件 | Run projection | 按 run_id + sequence，有限内存 |
| 表单草稿、布局 | 页面 state | 草稿默认仅内存；布局主题可 localStorage |
| Token | connection provider 内存 | 刷新需重新输入；退出清除 |
| URL | Router | 只放非秘密资源 ID |

服务切换先 abort 所有请求、关闭订阅、增 connectionEpoch、清 cache 与 projection、重置路由；迟到响应以 epoch 丢弃。不得将后端状态拷贝到多个全局 store。客户端时间不决定 Run 顺序或权限。React StrictMode 重挂载不得重复创建 Run/订阅；mutation 从用户事件发起，非 effect 自动触发。

## 契约交付
core 生成 OpenAPI JSON、实际 AgentEvent JSON Schema 与示例 fixtures，前端复制发布产物、记录 core commit、API major、SHA256；CI 校验文件 hash、重生成 TS 类型无 diff、运行 fixture 校验。实际契约与 V0.4 草案有冲突时先对齐，不以手写 any 或强制 cast 掩盖。新可选字段兼容，未知事件类型保留诊断并安全跳过，未知 major 拒绝启动操作。旧服务缺少可选功能则展示 unavailable，不能猜测接口。事件 schema 与 OpenAPI 分别验证。

## REST 映射（均相对 /api/v1，以实际发布契约为准）
| 操作 | 接口 |
|---|---|
| 工作区列表/注册 | GET/POST /workspaces |
| Agent 选择 | GET /agent-definitions |
| 会话列表/创建 | GET/POST /sessions |
| 会话详情 | GET /sessions/{id} |
| 历史/执行历史 | GET /sessions/{id}/messages, /runs |
| 开始 | POST /sessions/{id}/runs |
| 状态 | GET /runs/{id} |
| 订阅 | GET /runs/{id}/events |
| 回答 | POST /runs/{id}/resume |
| 取消 | POST /runs/{id}/cancel |
| 产物 | GET /runs/{id}/artifacts/{artifact_id}（可选） |

开始与恢复每次真实用户意图生成 client_request_id，网络失败用相同 ID、相同 payload 重试；不能因 202 响应丢失自动生成新 ID。刷新后若无请求记录，先核对 session runs 和消息，无法判定时要求用户确认，不自动重发。取消不承诺即刻成功，以终态为准。409 重新获取 run/pending interaction；401 清认证、停止订阅；403/404 不重试；410 走重同步；429/503 有界退避，仅对安全读自动重试，写操作复用幂等 ID 并显式重试。所有列表使用 opaque cursor，不拼造分页参数。

## 候选类型（不是已发布 DTO）
```ts
type RunStatus = 'CREATED'|'RUNNING'|'WAITING_USER'|'COMPLETED'|'FAILED'|'CANCELLED';
type TransportStatus = 'idle'|'connecting'|'live'|'reconnecting'|'offline'|'auth-required'|'incompatible';
interface StreamProjection { runId: string; lastApplied: number; transport: TransportStatus; }
```
API 调用层负责超时、错误规范化、响应检查；事件 reducer 纯函数，网络副作用仅 transport/coordinator。测试 mock 不得自动回退到伪造成功。
