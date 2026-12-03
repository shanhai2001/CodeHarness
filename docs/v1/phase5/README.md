# CodeHarness V0.5 详细开发方案

**主题：Web UI / React / REST + SSE**　设计日期：2026-12-03。

继承 V1.9、V0.2、V0.3、V0.4，独立前端仓库 codeharness-web。仅提供设计，不包含实际实现。核心 CLI 独立运行、SQLite、LangGraph、Mem0/Milvus Lite、Skill/MCP/Hook 保持不变。V0.5 面向本机单用户；多 Agent、工作流可视化及远程访问后置。

## 阅读顺序
- [总体架构](architecture.md)
- [页面布局与交互](ux-pages.md)
- [组件及设计系统](components.md)
- [状态与接口契约](state-and-contracts.md)
- [SSE 与重连](sse-client.md)
- [人工介入、Diff 与产物](interactions-diff.md)
- [安全](security.md)
- [部署与双仓库发布](deployment.md)
- [技术取舍](technology-decisions.md)
- [十个开发工作包](roadmap.md)
- [测试与验收](evaluation.md)
- [逐工作包提示词](agent-instructions.md)
- [参考资料](references.md)

## 使用方法
将 docs/phase5/ 复制到核心仓库 docs/ 供架构协作，并在独立前端仓库保存同一版本的专项设计（可保持 docs/phase5/ 相同路径）。不要覆盖 core 的 AGENTS、STATUS、代码或已更新契约。首先审查真实 V0.4 实现及验收证据，再从 P5-01 开始。前端建立独立 AGENTS 和进度、知识文档，分支开发、增量提交、人工确认合并。

## 自主补充及待确认
shadcn/ui、Tailwind、pnpm、React Router、TanStack Query、fetch parser、内存 token、三栏布局、有限任务看板、只读 Diff 为建议实施决策。实际版本、依赖许可、安全头、真实接口、静态部署与性能待验证。未访问本地代码、未运行前端或后端测试；不声称已经实现。若 V0.4 契约不支持功能，先申请独立 core 变更或显式降级。无 Docker 强制依赖。
统一设计包：前序设计见 [统一索引](../INDEX.md)。本阶段文档已位于对应目录，无需再次解压历史包。
