# 技术参考与核验范围

调研日期：2026-12-03。以下公开资料用于架构选型；不是运行实测或当前已锁定版本。实施前核对 release、许可、平台和实际 SDK API，不直接依赖 main 分支。

- Agent Skills 官方规范：https://agentskills.io/specification — SKILL.md 元数据、目录格式、渐进加载。
- Agent Skills 官方仓库：https://github.com/agentskills/agentskills — 规范与可用校验工具候选。
- MCP 官方 Python SDK：https://github.com/modelcontextprotocol/python-sdk — 客户端、传输、会话、工具与资源接口；P3-05 选稳定 release。
- MCP SDK client 文档：https://github.com/modelcontextprotocol/python-sdk/blob/main/docs/client/index.md — 客户端能力参考，签名以选定 release 为准。
- MCP transport 参考版本：https://modelcontextprotocol.io/specification/2025-11-25/basic/transports — stdio、Streamable HTTP 与旧 SSE 区别；实际协商版本待验证。
- MCP tools 参考版本：https://modelcontextprotocol.io/specification/2025-11-25/server/tools — schema、分页、变更通知、调用语义。
- MCP 安全实践：https://modelcontextprotocol.io/docs/tutorials/security/security_best_practices — token passthrough、SSRF、本地 server 风险。
- Claude Code Hook 文档：https://code.claude.com/docs/en/hooks — 生命周期与 handler 参考，不宣称行为兼容。
- 既有 CodeHarness V1.9、V0.2 设计：见 [统一索引](../INDEX.md) 中的总体设计与 phase2。

本阶段自定的命名、权限矩阵、阈值、Hook JSON 协议和工作包是设计建议，不是上述协议的强制标准。没有进行 SDK 安装、真实第三方连接或基准测试。
