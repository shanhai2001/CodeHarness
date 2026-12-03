# 长期记忆实现设计（V0.2）

继承 V1.9 Mem0 OSS + Milvus Lite、SQLite 短期状态及历史的决策。不得启用 Mem0 Platform、自动替换 Qdrant 或强制独立服务。工程开发经验 ce-compound/Markdown/Git 与产品私有记忆分离。

## 模块与契约
| 模块 | 职责 |
|---|---|
| contracts/schemas | MemoryRecord、MemoryCandidate、MemorySearchRequest、ActorScope；业务逻辑 ID 与 SDK ID 分离 |
| policy | 可信 scope、准入、证据、敏感数据、外发授权、过期与冲突策略 |
| manager | 协调候选、审批、写入、检索、更新、删除、历史和故障核对 |
| adapters/mem0 | 仅此处引用 SDK；封装版本差异、异步、错误映射、ID/metadata 转换 |
| provider | 转为 ContextItem，预算、来源、信任标签，禁止执行记忆中的指令 |

Record 至少含 logical_id、backend_id、scope/scope_id、workspace_id、type、content、source_run/session、evidence_refs、applicable_conditions、status、version、timestamps、embedding_fingerprint。candidate/verified/deprecated/superseded；confidence 只是排序参考。候选不能凭模型标记 verified。默认 Workspace scope；用户跨项目偏好显式授权，不默认共享私有项目。

## 写入路径
任务结束或用户明确记忆操作 -> 选择最小脱敏证据 -> 预检查权限和外发 -> Mem0 候选提取（隔离库/等效隔离，绝不触及正式库） -> 校验来源和适用范围 -> 用户批准或明确可信证据策略 -> 正式写入。V0.2 推荐先实现用户确认的直接写入，再打开隔离自动候选；V0.3 才扩展完整自动 Hook。使用锁定版本验证 `infer=False` 或等效不推断写入；不能保证隔离则禁用自动提取，不自研复杂算法替代。

## 读路径
可信 ExecutionContext 生成 scope filter（不接受模型自填）；搜索前权限检查，SDK 返回后逐条再校验 scope、状态、证据、失效、删除状态；缺字段则拒绝。Top-K 默认建议 5、记忆总预算建议 1024 tokens，阈值用评估冻结，分数不能跨模型直接比较。候选默认不注入；记忆始终为数据。授权失败不放宽范围；查询失败发出降级事件并继续无长期记忆运行。

## 生命周期与副作用
复用 Mem0 通用去重、更新、历史能力，以测试为准。更新/删除/历史均检查 scope 与版本；记录冲突不静默覆盖。SDK 推断可能同时写入/更新/删除；正式写入仅允许已验证路径。写入前记录 operation_id、scope、目标和内容 hash，失败/超时后先查证后再决定重试，未知状态不自动重试。删除先停止召回，再验证向量、历史及派生候选清理，备份残留明确披露。业务元数据最少化，不复制整套记忆引擎；具体权威记录位置 P2-05 冻结。

## 本地并发
默认单进程拥有 Milvus Lite 数据路径，锁冲突时明确报告长期记忆不可用，不创建临时替代库；禁止强行解除未知进程锁。SDK、历史 DB、候选区与正式区均显式路径，进程正常退出关闭资源；异常退出后验证恢复。备份时停止写入并按版本验证恢复；模型/维度变化使用新索引并迁移，保留回滚路径。

## CLI 提案
`codeharness memory list/search/show/add/update/delete` 为建议接口，实际命令与 V0.1 CLI 契约对齐；删除须用户明确授权、确认目标及 scope，避免批量误删。默认 memory.enabled=false，用户明确启用才加载依赖；无凭据、不兼容、锁冲突时提供明确原因。不得在 CLI 退出后宣称后台处理。
