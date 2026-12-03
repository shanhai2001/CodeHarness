# 角色配置、上下文与协作协议
| 角色 | 默认能力 | 禁止事项 |
|---|---|---|
| Requirement Analyst | 只读、AskUser | 写代码、变更权限 |
| Planner | 只读、结构化计划 | 执行计划、任意派生 |
| Developer | 分配 Worktree 内受控写 | 写 main、其他 Worktree、直接推送 |
| Reviewer | 指定集成 SHA 只读审查 | 修改候选代码、自己批准发布 |
| Test Runner | 受控测试（需真实沙箱或 trusted 授权） | 不受控宿主命令 |
| Integrator | 固定 Git 服务操作 | 任意 Shell、发布 main 未经授权 |

AgentDefinition 沿用 revision；新增 RoleBinding 绑定 definition_id/revision、model、provider、reasoning_effort（需能力支持）、prompt、tools/skills、memory_scope、permission ceiling。用户可按角色选择不同模型，计划确认后冻结 capability snapshot；不自动替换模型或静默升级权限。Integrator 是受控服务，不必由 LLM 扮演。Reviewer 与 Developer 独立上下文，不要求不同模型；同模型审查不能保证独立正确性。

## 上下文隔离
每个子任务创建独立 session、LangGraph thread_id 和消息/摘要；输入为用户已批准目标、当前任务验收、base SHA、必要依赖产物及相关规范，不复制整个父会话。恢复使用原 thread 与 capability snapshot；新 attempt 使用新 thread，明确引用旧结果。不可共享可变 graph state 或全局 mutable tool registry；每 Run 绑定 Workspace 与可见工具集合。

交接使用结构化 Handoff：task_id, attempt_id, base_sha, head_sha, summary, changed_paths, test_evidence[], unresolved[], artifact_ids[]。内容来自 Agent，按不可信数据处理；服务验证真实 Git SHA、文件范围和测试记录。接收方仅加载授权产物及有限摘要，重新核对证据。不建立任意 Agent 广播消息总线；持久化交接与显式依赖为唯一默认通信机制。长输出使用 artifact 引用，禁止秘密进入交接。

## Memory / Skill / MCP / Hook
复用 V0.2 MemoryPolicy，默认读取授权项目记忆，子任务候选记忆隔离；仅经过项目集成验收的证据可晋升可信项目经验。Mem0/Milvus Lite 由单宿主持有，共享适配器并对写入/必要查询串行化，实际并发能力 PoC；不得每个 Agent 启动一个共享文件数据库实例。MCP 连接只有在 server scope 和并发能力已验证时共享，否则按 Run 隔离或串行，默认未知外部副作用不并行。Hook 快照按 Run 固定；全局安全策略优先，审查角色不可使用开发者权限。新增 task 生命周期观察事件；权限不依赖自定义 Hook 成功执行。
