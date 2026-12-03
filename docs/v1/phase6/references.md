# 参考资料与复用边界
查阅日期：2026-12-03。以下官方资料用于设计依据，不代表已安装或锁定版本。
- [LangGraph Graph API](https://langchain-ai.github.io/langgraph/concepts/low_level/)：Send 动态 fan-out、StateGraph；用于评估纯计算并行，不替代业务任务持久化。
- [LangGraph 官方 subgraph 文档源码](https://github.com/langchain-ai/docs/blob/main/src/oss/langgraph/use-subgraphs.mdx)：调用级与持久化子图，避免共享 namespace；实际依赖版本验证。
- [LangGraph checkpoint 文档源码](https://github.com/langchain-ai/docs/blob/main/src/oss/langgraph/checkpointers.mdx)：checkpoint 边界及 pending writes，不等于外部副作用 exactly-once。
- [Git worktree](https://git-scm.com/docs/git-worktree)：add/list/remove 与 porcelain；共享 repo 元数据。
- [Git user manual](https://git-scm.com/docs/user-manual.html)：worktree/index/refs 区别。
- [Python asyncio tasks](https://docs.python.org/3/library/asyncio-task.html)：TaskGroup、取消、超时，不能吞取消异常。

实际 Git cherry-pick、SQLite migration、并发 checkpoint、MCP/Memory 兼容、OpenAPI 与前端构建均列为 PoC；不预先宣称版本支持或性能。前序设计见 [统一索引](../INDEX.md)，不覆盖真实工程。
