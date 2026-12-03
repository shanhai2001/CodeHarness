# 配置、持久化、事件与错误增量

以下为建议 schema，P3-01 根据现有实现核对；非现有可运行配置，不提前增加空开关。
```yaml
extensions:
  skills:
    enabled: true
    roots: ["~/.codeharness/skills"]
    allow_project_roots: false
  mcp:
    enabled: false
    max_connections: 4
    servers:
      fixture:
        enabled: false
        transport: stdio
        executable: /absolute/path/to/python
        args: ["/absolute/path/to/server.py"]
        env_refs: []
        allowed_tools: [echo]
        timeout_seconds: 30
  hooks:
    external_enabled: false
    handlers: []
```
示例 server 不可直接运行，路径需用户验证。全局可信配置/CLI 显式授权优先；项目仅能提出声明，不得直接执行、覆写安全字段。远程 transport 使用 `url` 与 `credential_ref`（不用明文 token），禁止 executable 与 url 同时存在。Pydantic discriminated union、未知键拒绝、列表整体替换；不允许任意字符串插值。授权记录独立于项目配置，绑定 digest、scope、能力、有效期及撤销。命令 Hook 配置含 id,event,priority,kind,argv,timeout,blocking,source_digest；blocking 失败固定 fail closed。模型无法修改配置。依赖通过 uv 锁定，MCP/Skill 校验可选 extra（PyYAML/jsonschema 若已有则复用），不自动运行安装器。

## 持久化候选
优先复用现有 config snapshot、tool_executions、events、interactions、artifacts；不足才新增：
| 表 | 字段与约束 |
|---|---|
| extension_grants | grant_id PK, scope_id, extension_id, fingerprint, capability_json, created_at, revoked_at；同一活跃授权唯一，秘密不入表 |
| run_capability_snapshots | run_id PK/FK, revision, manifest_json, digest, created_at；manifest 只保存安全引用 |
| hook_executions | id PK, run_id FK, logical_event_id, hook_id, revision, input_hash, status, decision_json, timestamps；unique(run_id,logical_event_id,hook_id,revision)，hash 不同冲突 |

P3-01 确认真实 ORM 与 V0.2 migration；新表须必要性证明。Alembic 新 revision 管理 app.db，LangGraph Checkpoint 与 Mem0/Milvus 文件不修改内部 schema。跨存储不可原子提交，恢复进行核对；不重写已发布 migration。候选记录状态沿用 PREPARED/RUNNING/SUCCEEDED/FAILED/UNKNOWN。授权撤销与执行前检查之间仍存在竞态，远端已发出的操作无法撤销。迁移前备份并验证旧 DB、失败迁移、恢复流程。

## 事件增量候选
`skill.activated`, `skill.rejected`, `mcp.connection.changed`, `mcp.catalog.changed`, `hook.completed`, `hook.failed`, `extension.degraded`。复用既有 tool/interaction/run events；不另建 event bus。payload 包含 extension_id、revision、状态、耗时、错误码、引用，不含完整 prompt、密钥、任意 stdout。Service 分配 sequence，终态持久化后不再追加该 run 的普通执行事件（终态 observer 诊断用日志或既定审计渠道）。Schema v1 的新增 type 兼容性先测旧 reader；未知 type 应忽略/展示通用状态，若不兼容则按 ADR 版本化，不擅自修改既有协议。

## 错误
优先使用 INVALID_REQUEST、PERMISSION_DENIED、UNSUPPORTED、TOOL_TIMEOUT、TOOL_FAILED、RECOVERY_REQUIRED、CONFLICT、CONTEXT_LIMIT、CANCELLED。可新增 EXTENSION_UNAVAILABLE、EXTENSION_CHANGED、MCP_PROTOCOL、HOOK_FAILED（同步契约、CLI、测试）。未知副作用用现有 UNKNOWN/RECOVERY_REQUIRED，不把网络错误统一标为可重试。脱敏详情保留 correlation_id、server/skill/hook ID 和建议操作，不显示凭据。
