# 工程知识索引

先按症状、模块、关键词搜索本索引及相关目录。暂无经过项目实际运行验证的经验条目。

- [沉淀规范](README.md)
- [知识条目模板](TEMPLATE.md)

新增条目时记录：标题、分类、关键词、适用版本、验证状态、相对路径。过时条目标记 deprecated 并指向替代文档。

- [SQLAlchemy 异步引擎缺少 greenlet](pitfalls/sqlalchemy-async-greenlet.md)：框架陷阱；关键词 SQLAlchemy、asyncio、aiosqlite；2.0.58，本机验证通过。
- [macOS 嵌套路径安全打开标志冲突](pitfalls/darwin-nofollow-any.md)：框架陷阱；关键词 openat、O_NOFOLLOW_ANY、O_RESOLVE_BENEATH；本机验证通过。
- [Git 私有副本丢失仓库配置导致状态偏差](pitfalls/git-snapshot-config-semantics.md)：可靠性；关键词 Git、filemode、忽略规则、换行；本机验证通过。
- [Python 3.10 跨任务取消可能丢失异常附加字段](pitfalls/python310-task-cancellation-metadata.md)：框架陷阱；关键词 asyncio、取消、未知副作用；本机验证通过。
- [LangGraph 可能继承外部追踪上下文](pitfalls/langgraph-inherited-tracing-context.md)：框架陷阱；关键词 LangGraph、LangSmith、tracing_context；上下文抑制本机验证通过，外发行为未测试。
- [Python 3.10 异步 LangGraph 中断上下文](pitfalls/langgraph-python310-interrupt-context.md)：框架陷阱；关键词 interrupt、RunnableConfig、Python 3.10；真实跨进程恢复本机验证通过。
- [LangGraph 无效恢复输入可能留在检查点](pitfalls/langgraph-invalid-resume-persisted.md)：框架陷阱；关键词 resume、interrupt、输入校验；双版本真实跨进程验证。
- [SQLite 事务内租约也可能过期](pitfalls/sqlite-lease-expiry-transaction.md)：可靠性；关键词 SQLite、租约、事务回滚；真实数据库故障注入验证。
- [持久化包装不能绕过原数据门控](pitfalls/persistence-envelope-data-guard.md)：安全与可靠性；关键词 JSON、工具结果、门控；双版本回归验证。

- [运行时初始化期间取消未产生终态](pitfalls/service-cancel-before-runtime.md)：可靠性；关键词 Service、取消、初始化；真实 SQLite 验证通过。

- [未知工具结果跨会话重试](pitfalls/unknown-effects-cross-session.md)：安全与可靠性；关键词 UNKNOWN、跨会话、租约；真实 SQLite 验证通过。
- [Python 3.10 CLI 运行中 SIGINT 未持久化取消](pitfalls/python310-cli-sigint.md)：框架陷阱；关键词 asyncio、SIGINT、CLI；macOS 双版本子进程验证，原因部分确认。
