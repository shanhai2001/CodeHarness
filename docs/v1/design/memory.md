# 长短期记忆专项设计（V1.8）

## 短期记忆（V0.1）
LangGraph State 保存线程执行状态，AsyncSqliteSaver 持久化至 checkpoints.db；app.db 保存业务消息、run、交互和事件。两者职责不同，不能假设跨库原子提交。Context Builder 按来源、信任和预算选择近期消息及工具结果，保持 tool-call/result 配对；V0.1 超预算明确停止，自动摘要及压缩在 V0.2 验证。恢复遵循 runtime.md，不将历史消息重复追加到已恢复的 State。

## 长期记忆（V0.2，Mem0 OSS 已选定，集成待验证）
采用 [Mem0 OSS](https://github.com/mem0ai/mem0) 的 Python SDK（mem0ai，具体版本验证后锁定），优先使用异步接口或经过验证的异步适配，不阻塞事件循环。不使用托管 Mem0 Platform，不要求独立 Memory Server。选择 Milvus Lite 作为首选向量后端，使用 Mem0 官方 milvus adapter；Qdrant Local 不再作为首选；Mem0 内部历史数据库与向量存储职责不同，不能假定 SQLite 是向量后端。LLM/Embedding 由可信用户配置，具体模型、维度、持久化路径及进程并发策略待验证；模型调用可能产生费用，外发项目数据需要授权。禁止默认向第三方发送源码、日志、密钥；遥测及网络行为需核实并限制。

| 模块 | 职责 |
|---|---|
| MemoryProvider | 检索授权范围内的相关记录，转换为带来源和信任标签的 ContextItem，按预算注入 |
| MemoryManager | 协调检索、候选生成、批准写入、更新、删除及错误处理 |
| MemoryPolicy | 轻量业务策略：分类、准入、证据、权限、适用条件及失效判断；不重写通用算法 |
| Mem0 adapter | 封装 SDK 类型、版本差异、元数据与 ID 映射、通用提取/去重/检索/更新/删除/历史能力 |

## 契约与可信写入
候选接口（设计而非已实现）：extract(request)->候选列表；search(request)->记录列表；upsert(record)->记录；delete(id,scope)->结果。提取不应直接修改可信库。Mem0 的推断写入可能自动增加、更新或删除记录，因此输入先脱敏和授权；自动提取仅允许在隔离候选区或等效安全适配中执行，不得修改正式库。经证据验证的记录可验证 `infer=False` 等不再推断的写入路径；具体版本行为、更新/删除接口与元数据保真必须测试。若无法分离候选与正式写入，禁用自动提取，只允许明确批准的直接写入；不满足安全门槛则暂缓长期记忆。不能凭模型自行设置 verified。

记录建议字段：memory_id、type、scope、scope_id、workspace_id、source、evidence_refs、content、tags、status、confidence（仅排序参考）、session_id、run_id、agent_id、created_at、updated_at、last_accessed_at、expires_at、version。类型 episodic、semantic、procedural、preference；negative 为带适用条件的经验标签。状态 candidate/verified/deprecated/superseded；规则或测试升级另记。CodeHarness 定义逻辑 ID 与业务元数据，物理 ID 映射及权威记录位置由 PoC 验证，避免重复建立通用记忆数据库。索引重建与变更历史能力须实测，不假定 SDK 保证。

## 作用域与生命周期
默认 Workspace 隔离；Session、Agent、User 作用域需显式授权，组织级延后。作用域由可信执行上下文生成，不接受模型指定的任意 ID；检索前限定范围，返回后再次校验。更新、删除、历史查询同样检查权限。命名空间与 metadata 过滤不等于访问控制。记忆是数据不是系统指令；未经验证的失败原因不能作为可信结论。冲突、去重、更新、过期、删除优先复用 Mem0 实际可用能力；框架不满足的业务策略才补充。删除需核对索引、历史及派生数据，区分逻辑失效与物理删除，向用户披露备份或保留限制。

## 运行链路
任务前授权检索→预算内注入→Agent 执行→Hook/Event 捕获证据→任务结束或重要纠正时提取候选→MemoryPolicy 校验→正式写入。避免每次工具调用都请求模型。独立 CLI 无常驻 Worker，退出前完成有界处理或明确报告未完成；未来异步任务必须持久化并定义恢复语义。默认检索失败可降级为无长期记忆并报告，禁止在授权失败时放宽过滤。写入失败不得声称成功或盲目重试。

## 工程知识与阶段边界
CodeHarness 自身开发知识由 Git/Markdown 与 ce-compound（兼容后试用）管理，与产品运行时 Mem0 区分；未来可作为只读知识来源，不自动将用户代码或私有记忆写入仓库。V0.1 不安装 Mem0、不引入向量库、不创建空壳。V0.2 完成 Mem0 验证后按需实现 contracts.py、schemas.py、policy.py、manager.py、provider.py、adapters/mem0.py。V0.3 再强化自动经验提取及 Hook 联动；V0.6 验证多 Agent 共享及并发。详见 [集成验证](../roadmap/memory-poc.md) 与 [ADR-024/025](../adr/decisions.md)。

## Milvus Lite 向量存储（V1.8）
- 使用 Mem0 的 `vector_store.provider=milvus`，通过本地文件 URI 接入 Milvus Lite，无需独立 Milvus 服务或 Docker。验证 `mem0ai`、`pymilvus`、`milvus-lite` 的版本组合、macOS ARM64/Linux 支持后锁定；V0.1 不安装这些依赖。
- SQLite 仍负责业务与 checkpoint，Milvus Lite 仅负责向量及相关 payload；Mem0 历史库另行显式配置。Embedding 模型和维度必须一致，不自动复用不同模型生成的向量。
- 建议路径：`~/.codeharness/memory/milvus.db`，历史库 `~/.codeharness/memory/history.db`；实际文件/目录形态按锁定版本验证。正式区和候选区必须有独立且可验证的隔离边界。
- 本地存储不承诺跨进程共享。验证同一数据路径的锁与并发行为；默认仅允许单进程持有，其他 CLI 明确报告记忆不可用并降级，不得静默创建替代库。进程退出释放资源。若未来需要共享，评估统一 Memory Service 或 Milvus Standalone；不提前引入。
- 更换向量后端或 Embedding 模型需要明确的数据迁移/重建计划、备份与验收，不仅是修改配置。Milvus Lite 不满足门槛时按 ADR 重新评估 Qdrant Local 或其他方案，不自动切换。
- 参考：[Mem0 Milvus 文档](https://docs.mem0.ai/components/vectordbs/dbs/milvus)、[Milvus 集成教程](https://milvus.io/docs/quickstart_mem0_with_milvus.md)。
