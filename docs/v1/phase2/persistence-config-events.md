# 配置、持久化与事件增量

## 配置草案（非现有可用配置）
```yaml
context:
  auto_compact: true
  soft_ratio: 0.85
  target_ratio: 0.65
  safety_margin_ratio: 0.05
  max_compactions_per_run: 8
memory:
  enabled: false
  auto_extract: false
  top_k: 5
  max_context_tokens: 1024
  vector_backend: milvus
  local_path: ${CODEHARNESS_HOME}/memory/milvus.db
  history_path: ${CODEHARNESS_HOME}/memory/history.db
  external_processing_allowed: false
```
字段仅在实现后注册；路径由可信配置解析，不允许任意环境变量插值，若 CODEHARNESS_HOME 未设置使用现有默认目录规则。LLM/Embedding provider、模型 revision、维度及候选路径在 P2-05 确认。默认不外发、不静默启用远程 API/遥测。模型密钥沿用环境变量/安全凭据，不提交仓库。验证 0<target<soft<1，预算为正，目录权限及路径隔离正确；旧配置可读取，不自动扩大权限。

## 数据变更（候选，不提供未经验证的迁移脚本）
app.db 继续保存原始消息、运行、工具执行、事件。建议增加 context_summaries（id/session_id/revision/source_digest/previous_id/content_json/token_before/token_after/model_id/prompt_revision/created_at；unique session_id+revision），memory_operations（operation_id/scope_id/action/target_id/payload_hash/status/backend_id/error_code/timestamps；不存敏感原文）。若现有表能承担职责则复用，P2-01/05 确认，Alembic 新 revision 前后进行备份、迁移、旧数据读取和故障注入验证。不得直接修改 V0.1 已发布迁移或 LangGraph 管理的表。摘要引用与 checkpoint 更新非原子，恢复需核对。Milvus 文件或目录及 Mem0 history DB 由对应组件管理。

## 事件候选
context.budget、context.compaction.started/completed/failed、memory.retrieval.completed/degraded、memory.operation.completed/unknown。正式命名先比对现有 AgentEvent Schema；通过版本化兼容扩展，保留 run_id/session_id/sequence 和既有 SSE 语义，不随意改动旧 schema。payload 仅数值、状态、引用、脱敏错误，不记录全文/密钥。Service 统一分配 sequence。

错误优先复用 CONTEXT_LIMIT、PERMISSION_DENIED、CONFLICT、RECOVERY_REQUIRED、CANCELLED、UNSUPPORTED；确有必要新增 MEMORY_UNAVAILABLE、MEMORY_WRITE_UNKNOWN，需同步契约、CLI 退出和测试。记忆降级不伪装成功，授权失败不可降级为无过滤检索。
