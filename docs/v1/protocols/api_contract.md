# REST / SSE v1 契约（V0.4 实现）
HTTP JSON，所有请求和响应字段使用 snake_case；版本 /api/v1。后端 OpenAPI 是未来发布源；当前文件为语义基线，正式 OpenAPI 在 API 工作包生成并契约测试。禁止将浏览器请求直接映射到任意宿主操作。
| Method & path | 请求 | 成功响应 |
|---|---|---|
| POST /workspaces | root_path,name | 201 WorkspaceView |
| GET /workspaces | cursor,limit | 200 page |
| POST /sessions | workspace_id,definition_id,revision,title | 201 SessionView |
| GET /sessions | workspace_id,cursor,limit | 200 page |
| GET /sessions/{id} | — | 200 SessionView |
| GET /sessions/{id}/messages | cursor,limit | 200 page |
| POST /sessions/{id}/runs | client_request_id,message,overrides | 202 RunHandle |
| GET /runs/{id} | — | 200 RunView |
| GET /runs/{id}/events | after_sequence 或 Last-Event-ID | 200 text/event-stream |
| POST /runs/{id}/resume | interaction_id,client_request_id,answer | 202 RunHandle |
| POST /runs/{id}/cancel | — | 202 RunHandle |

RunHandle: run_id,session_id,status。RunView: handle,usage,error,pending_interaction,last_sequence。WorkspaceView: id,name,backend_type,capabilities；路径仅授权客户端可见。SessionView: id,workspace_id,definition_id,revision,title,updated_at。Page: items,next_cursor。错误统一 error:{code,message,retryable,correlation_id}；400 参数、401 未认证、403 拒绝、404 不存在、409 状态或幂等冲突、410 cursor 过期、422 schema 校验、429 限流、500 内部错误。重复同键同内容返回已有资源。

SSE 每条事件 `id: <sequence>`、`event: agent`、`data: <AgentEvent JSON>`；空行结束。每 run sequence 递增；客户端以 run_id+sequence 去重，重连用 cursor，历史缺失返回 410 后查询状态。订阅与运行独立，终态事件后结束流。心跳不持久化，不占用序列号。events.schema.json 约束信封及部分关键 payload，新增类型必须允许旧客户端忽略；完整 payload schema 在 API 工作包冻结。

默认回环监听和本地认证，Origin/CORS 白名单；禁止通过 query string 传递密钥。浏览器 SSE 可用 fetch streaming 携带 Authorization。前端不访问 DB；协议破坏性变化提升主版本。
