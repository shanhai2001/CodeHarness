# 持久化、配置、REST/SSE、CLI 契约草案
P7-01 对照真实数据库和 API，优先复用，不改已发布 Alembic revision；SQLite WAL、短事务、外键、busy timeout、独立 async session、备份迁移和 integrity_check 延续。
| 表 | 字段及约束 |
|---|---|
| workflows | id,name,workspace_id,archived_at,active_draft_id |
| workflow_revisions | workflow_id,revision,canonical_json,hash,schema_version,role_snapshot_refs,published_at; UNIQUE(workflow_id,revision) |
| workflow_drafts | workflow_id,version,definition_json,layout_json; optimistic version |
| workflow_runs | id,workflow_id,revision,workspace_id,input_json,scope_snapshot,base_sha,status,version,cancel_intent,budget_json,request_key; scoped UNIQUE request key |
| workflow_nodes | id,workflow_run_id,node_id,iteration_path,parent_execution_id,status,version,output_json,decision_json; UNIQUE(run,node_id,iteration_path) |
| workflow_attempts | id,node_execution_id,ordinal,child_kind,child_id,launch_key,status,evidence; UNIQUE(node,ordinal), UNIQUE(launch_key), unique child reference |
| workflow_events | workflow_run_id,sequence,type,payload,created_at; PK(run,sequence) |
| workflow_operations | id,run_id,kind,idempotency_key,request_hash,status,evidence; UNIQUE(run,idempotency_key) |
复用 interaction 表的 scope 机制；若真实约束不允许则独立 workflow interaction 表，统一 Service。预算 ledger 复用原 reservation，绑定 workflow parent。状态、decision、事件同事务；跨 Git/checkpoint 的 intent 对账另行处理。归档不级联删除执行记录；布局可随草稿版本独立保存。

```yaml
workflow:
  enabled: false
  max_definition_nodes: 64
  max_depth: 4
  max_iterations: 5
  hard_max_iterations: 10
  max_leaf_executions: 256
  max_parallel: 2
  max_attempts: 2
```
配置只能收紧全局安全上限，项目配置不得扩大。时间/Token/费用使用既有预算；用户确认额度后执行。所有值是建议初值。

| Method / 相对 /api/v1 | 语义 |
|---|---|
| GET/POST /workflows | 分页/创建草稿 |
| GET /workflows/{id} | 元数据、draft version、published revisions |
| PUT /workflows/{id}/draft | If-Match 更新定义/布局，冲突 409 |
| POST /workflows/{id}/validate | 结构化诊断，JSON pointer 与 node_id |
| POST /workflows/{id}/publish | 冻结 revision；幂等；不执行 |
| POST /workflows/{id}/archive | 归档，不删除运行记录 |
| GET /workflows/{id}/revisions/{revision} | 读取/导出固定定义 |
| POST /workflow-runs | workflow_id,revision,workspace_id,inputs,client_request_id；202 |
| GET /workflow-runs | scope/游标分页 |
| GET /workflow-runs/{id} | 权威状态、revision、预算、snapshot_seq |
| GET /workflow-runs/{id}/nodes | 节点实例、iteration path、child refs；分页 |
| GET /workflow-runs/{id}/events | SSE 游标重放 |
| POST /workflow-runs/{id}/resume | workflow scope interaction_id,answer,request_id |
| POST /workflow-runs/{id}/cancel | 持久化取消 intent；202 |
子 Run/TaskGroup 原接口不变，原 scope 的审批仍走原接口。导入通过创建/更新 draft 实现，不从路径读取任意宿主文件。请求/响应 DTO 由真实 OpenAPI 生成，API 兼容旧客户端。错误码候选 WORKFLOW_INVALID、REVISION_CONFLICT、ROLE_UNAVAILABLE、NODE_OUTPUT_INVALID、LOOP_LIMIT、BUDGET_EXCEEDED、RECOVERY_REQUIRED、INTERACTION_STALE；字段错误返回 node id、pointer 与脱敏说明。

事件：workflow.created/started/waiting_user/completed/failed/cancelled、node.ready/started/waiting_user/succeeded/failed/skipped、branch.selected、loop.iteration_started/finished、workflow.recovery_required、workflow.budget_exhausted。事件含 run id,seq,node_execution_id,iteration_path,revision,child refs，独立 schema；不复制高频 token delta，不承诺跨流全局序。SSE 先持久化后广播，游标过期按 V0.4 410 重同步；snapshot_seq 与 snapshot 状态一致，前端应用后续事件。REST 权威终态，断开不取消。CLI 候选 `codeharness workflows validate file.yaml`、`import file.yaml`、`publish <id>`、`run <id> --revision <n>`、`show/watch/cancel <run-id>`；resume 通过交互式或结构化输入，真实 CLI 风格以基线为准。
