# CodeHarness V0.2 详细开发方案

日期：2026-12-03 | 独立补充设计包 1.0 | 上游设计基线 V1.9 | 软件目标 V0.2

## 使用方式
这是补充设计，不是 V1.9 的替代包，不含业务代码。先确认 V0.1 实际完成并验收，将 `docs/phase2/` 放入核心仓库的同名目录（在任务分支操作）；不要覆盖原 AGENTS、STATUS、ADR 或 V0.1 文档。历史独立包原 ZIP SHA256：`594ef96093b7febbb789e7f67744a52ba17fd57eac8d4bf2a917d53deef19454`。

入口：[开发路线](roadmap.md)、[执行指令](agent-instructions.md)、[验收](evaluation.md)。

## 目标与边界
在现有 StateGraph、SQLite、AsyncSqliteSaver、OpenAI-compatible Provider、工具安全边界上增加可测量的上下文预算、自动压缩、长期记忆及检索增强。Mem0 OSS + Milvus Lite 为既定选型；不强制 Docker、PostgreSQL、Redis、独立服务。CLI 独立运行。新增能力可禁用，禁用时 V0.1 行为保持兼容。V0.3 的完整 Hook、自动学习联动、Skill/MCP，V0.4 服务化、V0.5 Web、V0.6 多 Agent 不提前实现。

## 文档索引
- [总体设计与契约](context-engineering.md)
- [Token 管理](token-management.md)
- [上下文压缩](compaction.md)
- [长期记忆详细设计](memory.md)
- [Embedding 选型与实验](embedding.md)
- [代码检索](code-retrieval.md)
- [配置、持久化与事件](persistence-config-events.md)
- [技术取舍与待确认 ADR](decisions.md)
- [十个工作包及分支](roadmap.md)
- [评估与验收](evaluation.md)
- [逐工作包执行提示词](agent-instructions.md)
- [原始测试计划 M01–M23](../roadmap/memory-poc.md)
- [官方参考来源](references.md)

新增策略（压缩阈值、评估指标、默认关闭长期记忆等）为实施建议，须在 P2-01 冻结；未运行 V0.1 代码、真实模型、Mem0 或 Milvus，不能宣称功能完成。

统一设计包：前序设计见 [统一索引](../INDEX.md)。本阶段文档已位于对应目录，无需再次解压历史包。
