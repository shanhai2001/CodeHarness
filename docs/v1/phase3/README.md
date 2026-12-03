# CodeHarness V0.3 — Harness 扩展详细开发方案

设计日期：2026-12-03。独立补充包，以 V1.9 与 V0.2 详细方案为基线；不覆盖原始文档、不修改业务代码。目标：Skill、MCP、Hook 和动态能力注册，保持单 Agent、CLI 独立运行及五层架构。

## 阅读入口
- [总体架构](architecture.md)
- [Skill 系统](skills.md)
- [MCP 客户端](mcp.md)
- [Hook 生命周期](hooks.md)
- [安全与恢复](security.md)
- [运行时集成](integration.md)
- [配置、持久化、事件](persistence-config-events.md)
- [技术取舍](technology-decisions.md)
- [11 个开发工作包](roadmap.md)
- [测试与验收](evaluation.md)
- [逐包开发提示词](agent-instructions.md)
- [公开技术参考](references.md)

## 使用
仅将 `docs/phase3/` 复制到核心仓库 docs 下；先确认 V0.2 完成并经用户验收，从 P3-01 开始。若实际代码与设计不同，记录差异，优先保留已验证行为并由用户批准重大变更。每工作包独立分支、增量提交、测试、经验沉淀、人工合并；禁止直接 main 开发。

## 选型与边界
Agent Skills 开放格式、官方 MCP Python SDK、stdio + Streamable HTTP、复用现有 HookManager 并扩展受控命令 Hook。MCP 与外部 Hook 默认关闭；未隔离本地程序仅在 trusted 且明确授权后运行。OAuth 自动流程、旧 SSE、插件市场、完整沙箱、后台服务、多 Agent、Web UI 均延后。确切 SDK 版本、平台支持与性能待 PoC。无 Docker 强制依赖。保持 V0.2 Mem0 + Milvus Lite，不重新设计记忆系统。

本包共 13 份新增 Markdown，含 11 个工作包、12 项 MCP PoC、30 项系统测试；原独立包附 41 份基线文件（现已去重）。所有内容为设计，不代表实现完成。未接触用户本地代码或执行 Git 操作。

统一设计包：前序设计见 [统一索引](../INDEX.md)。本阶段文档已位于对应目录，无需再次解压历史包。
