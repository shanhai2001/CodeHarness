# 数据库物理设计
SQLite 应用库 `app.db` 与 `checkpoints.db` 分离。DDL `schema.sql` 是 V0.1 唯一建表基线。所有 ID 为 UUID 字符串（工具执行 ID 可为确定性 UUID），时间为 UTC RFC3339 固定格式，JSON TEXT 通过 json_valid 校验并由应用做语义校验。需 SQLite 支持 JSON 函数和部分索引。所有连接启用 foreign_keys，busy_timeout=5000（初始值），本地磁盘采用 WAL，关键记录默认 synchronous=FULL。不要放在不支持锁语义的网络盘上。

```mermaid
erDiagram
 WORKSPACES ||--o{ SESSIONS : contains
 AGENT_DEFINITIONS ||--o{ SESSIONS : configures
 SESSIONS ||--o{ RUNS : contains
 RUNS ||--o{ MESSAGES : produces
 RUNS ||--o{ TOOL_EXECUTIONS : executes
 RUNS ||--o{ INTERACTIONS : requests
 RUNS ||--o{ EVENTS : emits
 RUNS ||--o{ ARTIFACTS : owns
 RUNS o|--o{ RUNS : parent
```
## 表与字段语义
| 表 | 字段要点 | 索引/约束 |
|---|---|---|
| workspaces | id/name/root_path/backend_type/created_at/archived_at；本地路径规范化 | root_path 唯一；归档不删文件 |
| agent_definitions | id/revision/name/config_json/created_at；不可变配置版本，密钥只存引用 | 联合主键 |
| sessions | id/workspace_id/definition_id+revision/agent_id/thread_id/title/时间/归档 | thread 唯一，workspace+更新时间 |
| runs | 输入、配置快照、模型、用量、状态、租约 owner/until/epoch、next_sequence、错误及时间 | session+request 幂等键、每 session 单活跃 run、parent_run 自关联 |
| messages | run_id、ordinal、role、结构化内容；历史按 run 创建时间及 ordinal 查询 | run+ordinal 唯一；完整消息才写入 |
| tool_executions | tool_call_id、工具名与版本、参数摘要及脱敏 JSON、状态、结果、时间 | run+call 唯一；成功必须有结果 |
| interactions | 问题、答案、kind、审批摘要、请求幂等键、状态与时间 | 每 run 最多一个待答问题 |
| events | run、sequence、type、version、payload、时间 | run+sequence 唯一；最多一个终态事件 |
| artifacts | 相对路径、大小、摘要、媒体类型 | 路径唯一；内容保存在私有目录 |
| schema_migrations | version/applied_at | 版本唯一 |

## 事务和并发
1. 创建 run：BEGIN IMMEDIATE，检查幂等键与请求哈希，插入 CREATED；唯一索引阻止同会话第二个活跃 run。相同键不同请求返回冲突。
2. 获取租约：CAS 更新 owner/epoch/until，状态与租约共同检查；每次状态更新、事件提交验证 epoch。租约仅约束应用写入，不是对外部 Shell 的 fencing；旧进程无法确认停止时不得接管并执行外部副作用。V0.1 同一数据目录用 OS 进程锁保证单执行进程，未来服务化再增加资源锁和隔离。
3. 事件：同一事务读取并递增 next_sequence，插入事件，必要时更新 run 状态；提交后广播。终态与终态事件原子写入。
4. 工具：PREPARED 和 RUNNING 分别在副作用之前提交，成功结果在返回图之前提交；外部 I/O 不在 SQL 事务中。UNKNOWN 需要人工核对或确定性验证。
5. AskUser：持久化交互稳定 ID；只有确认 checkpoint 已包含等待点后才对外标记 WAITING_USER。提交回答 CAS PENDING→ANSWERED，保存幂等键，随后 resume。若崩溃，根据 checkpoint 是否消费答案恢复；不能盲目重复 resume。
6. Checkpoint 与应用库非原子：启动时核对 graph thread、run_id、交互、工具记录；投影缺失可重建，无法证明一致则停止并提示诊断。取消等待中的 run 后，禁止旧 checkpoint 再恢复；创建下一 run 前明确清理或重建其可用会话状态，不能沿用挂起节点。

## 数据生命周期
默认保留历史，归档不影响物理文件。清理只在无活跃 run 时进行；先备份、按外键逆序删除应用记录，再通过框架支持的 API 清理 thread，最后清理 artifacts；失败可重试并记录清理进度。不能直接删除框架内部表。备份使用 SQLite backup API 或停机一致备份，两个库与 artifacts 同批记录版本，恢复后对账。日志、参数和模型私有 metadata 均须脱敏；必要恢复数据不得以明文存储密钥。V0.1 不实现加密数据库，依赖用户私有目录权限并明确风险。

## 迁移（V1.6）
SQLAlchemy 2.x ORM + aiosqlite 管理业务库；Alembic 是唯一业务迁移执行器及版本权威，新增框架管理的 alembic_version 表。保留既有 schema_migrations 表作为可选历史审计记录，不作为第二套迁移状态机；新安装不依赖其内容。schema.sql 保持十张原业务/审计表的设计基线，初始 Alembic revision 与其约束等价，不在运行时另行执行 DDL。迁移锁覆盖整个升级；启动前检查当前 revision 是否受支持，备份后执行；SQLite DDL 事务及 batch migration 须实测，不能假设失败必然原子回滚，失败时停止并按备份恢复流程处理。不要用 create_all 或 executescript 替代迁移。AsyncSqliteSaver 自主管理 checkpoints.db，不纳入 Alembic。所有业务连接设置 PRAGMA，短事务、无外部 I/O；BEGIN IMMEDIATE 在适配层验证而非与 ORM 隐式事务冲突。SQLite 单写者限制仍存在；不引入 PostgreSQL、Redis、Docker 作为基础依赖。

## P1-02 本地目录与启动校验
应用库的父目录必须预先存在，由当前用户拥有且不向组或其他用户授予访问权限；不自动修复现有目录权限。新建数据库及备份使用用户专有权限，拒绝数据库路径为符号链接。连接要求 WAL、外键、busy_timeout 与 synchronous=FULL；无法启用 WAL 时停止。启动前只读检查 Alembic revision，缺失或未知版本须先迁移或人工核对。跨进程迁移使用非阻塞锁，不在锁冲突时自动重试；当前锁实现依赖 POSIX，其他平台显式拒绝。
