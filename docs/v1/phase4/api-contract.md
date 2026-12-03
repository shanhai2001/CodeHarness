# REST API v1 详细契约

沿用 V1.9 `/api/v1`、snake_case、REST + SSE。以下为实施契约草案；P4-01 比对实际接口，P4-05 发布由 FastAPI 生成的 OpenAPI，并做契约测试。所有业务路由先认证，再按 workspace 授权，禁止任意宿主路径访问。

| Method / path（相对 /api/v1） | 输入 | 成功响应 |
|---|---|---|
| POST /workspaces | root_path,name（须已在可信允许清单） | 201 WorkspaceView |
| GET /workspaces | cursor,limit | 200 Page |
| GET /agent-definitions | cursor,limit | 200 Page（新增只读，供创建会话） |
| POST /sessions | workspace_id,definition_id,revision,title | 201 SessionView |
| GET /sessions | workspace_id,cursor,limit | 200 Page |
| GET /sessions/{id} | — | 200 SessionView |
| GET /sessions/{id}/messages | cursor,limit | 200 Page |
| GET /sessions/{id}/runs | cursor,limit | 200 Page（新增，用于重连/历史） |
| POST /sessions/{id}/runs | client_request_id,message,overrides | 202 RunHandle |
| GET /runs/{id} | — | 200 RunView |
| GET /runs/{id}/events | after_sequence 或 Last-Event-ID | 200 SSE |
| POST /runs/{id}/resume | interaction_id,client_request_id,answer | 202 RunHandle |
| POST /runs/{id}/cancel | 无 body | 202 RunHandle |
| GET /runs/{id}/artifacts/{artifact_id} | — | 200 安全下载（新增，按需求实现） |

WorkspaceView: id,name,backend_type,capabilities；路径只在已授权范围内展示。SessionView: id,workspace_id,definition_id,revision,title,updated_at。RunHandle: run_id,session_id,status；RunView 增加 usage,error,pending_interaction,last_sequence,cancel_requested（可选）；interaction 必须含 kind/question/options/answer_schema 及审批摘要，禁止返回秘密。消息包含 id,run_id,ordinal,role,content,created_at；仅公开结构化内容，不返回私有推理或内部 state。AgentDefinition 返回 id,revision,name,capabilities 等脱敏字段，不能返回配置凭据。

```json
{"client_request_id":"req-001","message":"检查登录模块","overrides":{}}
```
```json
{"run_id":"r1","session_id":"s1","status":"CREATED"}
```
```json
{"interaction_id":"i1","client_request_id":"answer-001","answer":{"option_id":"fix"}}
```
answer 的真实形态以既有 single/multi/text/approval schema 为准；不另造 AskUser 协议。审批与需求选择不可混用。未知字段拒绝；overrides 只允许白名单中的非权限扩大项，禁止指定任意命令、模型 URL、secret、路径、MCP 连接或 Hook。

## 错误与分页
统一 `{"error":{"code":"CONFLICT","message":"...","retryable":false,"correlation_id":"..."}}`；400 语义错误、401 缺认证/无效凭据（WWW-Authenticate: Bearer）、403 无权、404 不存在或跨作用域对象（防枚举）、409 状态/幂等冲突、410 事件游标过期、413 请求过大、422 schema、429 限额、503 未就绪/忙、500 内部错误。FastAPI 默认验证异常需映射，日志与响应脱敏；不能把所有 500 标可重试。重试 start/resume 必须用原 client_request_id。

分页 limit 默认 50 最大 200；稳定排序 (created_at,id)，消息按 (run_created_at,run_id,ordinal)；不使用 OFFSET 作为跨页一致性保证。cursor 编码版本、查询类型、范围、排序锚点，可加入 HMAC，绝不作为授权凭据；拒绝跨资源复用。新增数据/归档可能影响分页，不承诺全局 snapshot；需要一致性时记录查询水位。所有请求/响应示例均为草案。

## 契约发布
OpenAPI + AgentEvent JSON Schema 作为两类正式产物，固定 operationId，CI diff 检查破坏性变更，前端 V0.5 从发布文件生成 TS 类型。API 不直接序列化 ORM 或 graph checkpoint；SSE payload schema 独立测试。禁止为未来 UI 提前开放任意文件读取、Shell、凭据管理或远程配置写入 API。
