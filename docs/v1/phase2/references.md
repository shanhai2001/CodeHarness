# 官方参考与验证边界

调研日期：2026-12-03。以下为公开文档/源码入口，实际安装时记录所用 release 与 commit，不能将 main 分支文档视作锁定版本的 API。

- [LangGraph memory](https://github.com/langchain-ai/docs/blob/main/src/oss/langgraph/add-memory.mdx)：短期消息管理与裁剪参考。
- [LangChain trim_messages](https://reference.langchain.com/python/langchain-core/messages/utils/trim_messages)：可复用消息处理接口；仍需验证自有 tool group。
- [SummarizationMiddleware](https://reference.langchain.com/python/langchain/agents/middleware/summarization/SummarizationMiddleware)：摘要触发与近期消息保留参考；不默认更换 Runtime。
- [LangMem short-term reference](https://langchain-ai.github.io/langmem/reference/short_term/)：压缩组件备选研究，不改变 Mem0 长期记忆选型。
- [Codex compact.rs](https://github.com/openai/codex/blob/main/codex-rs/core/src/compact.rs)、[context_window.rs](https://github.com/openai/codex/blob/main/codex-rs/core/src/session/context_window.rs)：压缩和窗口预算设计参考，非 Python 可直接依赖。
- [tiktoken](https://github.com/openai/tiktoken)、[OpenAI token cookbook](https://github.com/openai/openai-cookbook/blob/main/examples/How_to_count_tokens_with_tiktoken.ipynb)：模型编码与消息计数参考，不能保证任意兼容服务精确。
- [Mem0 OSS configuration](https://github.com/mem0ai/mem0/blob/main/docs/open-source/configuration.mdx)、[OSS migration](https://github.com/mem0ai/mem0/blob/main/docs/migration/oss-v2-to-v3.mdx)：SDK 接口和配置随版本变化，特别是 search filters；PoC 不混用平台 API。
- [Mem0 add](https://github.com/mem0ai/mem0/blob/main/docs/core-concepts/memory-operations/add.mdx)：推断与原始写入的差异；原始写入也可能重复，必须验证。
- [Milvus Mem0 integration](https://milvus.io/docs/quickstart_mem0_with_milvus.md)、[Milvus Lite](https://milvus.io/docs/milvus_lite.md)：本地部署与集成；2.x/3.x 持久化格式存在迁移差异，须锁定兼容组合，不假设 .db 必然是单文件。
- [Qwen3-Embedding-0.6B](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B)、[BGE-M3](https://huggingface.co/BAAI/bge-m3)：候选模型卡，未实测本项目效果。
- [ripgrep](https://github.com/BurntSushi/ripgrep)、[Tree-sitter](https://github.com/tree-sitter/tree-sitter)：代码检索参考。

本包完成的是设计与官方资料核对，不包含实际 SDK 安装、模型评测、代码执行或本地 Git 操作。
