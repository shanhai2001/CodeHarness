# 持久化、配置与事件增量
以下为候选迁移，不是已存在表。P6-01 检查真实 V0.5 schema 与 Repository，优先复用；Alembic 新 revision，禁止修改已发布 migration。SQLite WAL、短事务、外键、busy timeout 延续；单宿主多个 async Run 不共享可变 SQLAlchemy session，每个事务独立 session。验证 checkpoint 并行及 Mem0 单实例。无需新增外部数据库。

| 表 | 核心字段/约束 |
|---|---|
| task_groups | id,workspace_id,root_session_id,base_sha,integration_sha,status,publication_status,active_revision,version,cancel_requested_at,created_at |
| task_plans | group_id,revision,plan_json,plan_hash,approval_id; UNIQUE(group_id,revision) |
| tasks | id,group_id,revision,key,role_binding_json,status,write_scope_json,base_sha,accepted_sha,version; UNIQUE(group_id,revision,key) |
| task_dependencies | task_id,depends_on_id; composite PK; group/revision 一致性校验 |
| task_attempts | id,task_id,ordinal,run_id,session_id,thread_id,status,epoch,checkpoint_ref; UNIQUE(task_id,ordinal), UNIQUE(run_id), UNIQUE(thread_id) |
| worktree_records | id,group_id,attempt_id,repo_identity,branch,path,base_sha,head_sha,state,version; UNIQUE(path), UNIQUE(repo_identity,branch) |
| task_operations | id,group_id,task_id,kind,idempotency_key,request_hash,state,evidence_json; UNIQUE(group_id,idempotency_key) |
| task_group_events | group_id,sequence,type,payload,created_at; PK(group_id,sequence) |

单活跃 attempt 使用部分唯一索引或实际等价事务约束；任务和依赖跨 group 防护；group 级交互优先扩展现有 interactions（显式 scope），若现有 run_id NOT NULL 不可安全迁移则独立表，保持同一 service contract。budget reservations 使用 task_operations 或专门 ledger，预留/结算原子幂等。业务状态与对应事件同事务提交，group stream 只引用必要 child run event，不复制高频 token delta。新增事件 schema 单独版本化，现有 AgentEvent 不破坏。

```yaml
multi_agent:
  enabled: false
  max_parallel: 2
  max_tasks: 16
  max_attempts: 2
  max_replans: 2
  require_plan_approval: true
  require_publish_approval: true
  worktree_root: ~/.codeharness/worktrees
  cleanup: manual
```
配置遵循 V1.9 优先级和可信项目规则；require_publish_approval 不允许关闭，项目配置不得扩大宿主权限；预算和并发上限在 P6-01 校准，用户显式开启；不保存 secrets。事件候选 `task_group.created`, `plan.proposed`, `plan.approved`, `task.ready`, `task.started`, `task.waiting_user`, `task.integrated`, `task.failed`, `worktree.recovery_required`, `integration.conflict`, `review.completed`, `publication.requested`, `publication.completed`, `task_group.completed` 等。每个 group 单调 sequence，Run sequence 独立；不声称跨流全局顺序。错误码候选 PLAN_INVALID, PLAN_STALE, TASK_BLOCKED, BUDGET_EXCEEDED, WORKTREE_CONFLICT, RECOVERY_REQUIRED, INTEGRATION_CONFLICT, PUBLISH_STALE。错误映射遵循 V0.4，不泄露秘密或任意路径。

迁移验收：真实旧 DB 备份、升级、旧会话与事件完整、FK/integrity_check、迁移中断与恢复；禁止将新 migration 自动应用到未备份的用户真实数据。降级有数据损失时明确拒绝，提供导出与备份恢复。
