# CodeHarness V0.4 详细开发方案

**主题：Agent Service / REST / SSE / Run Scheduling**　设计日期：2026-12-03。

继承 V1.9、V0.2、V0.3；本包只提供设计，不包含实现。V0.4 保留 CLI 独立运行，新增可选本机常驻服务、单槽持久化调度、人工介入、取消、SSE 重放、权限与运维；V0.5 再做 React。保持 SQLite、LangGraph、Mem0/Milvus Lite 及扩展机制，不新增强制外部服务。

## 阅读顺序
- [总体架构](architecture.md)
- [服务生命周期](service-lifecycle.md)
- [调度与恢复](scheduler.md)
- [REST 接口](api-contract.md)
- [SSE 协议](sse-events.md)
- [安全](security.md)
- [持久化、配置、事件](persistence-config-events.md)
- [CLI 与部署](cli-deployment.md)
- [技术取舍](technology-decisions.md)
- [九个工作包](roadmap.md)
- [测试与验收](evaluation.md)
- [逐包开发提示词](agent-instructions.md)
- [参考资料](references.md)

## 使用方法
仅复制 `docs/phase4/` 到实际核心仓库 `docs/`，不要覆盖已有 AGENTS.md、STATUS 或代码。统一包中的 references 链接已调整为平铺目录。先确认 V0.3 已验收，从 P4-01 开始。禁止直接在 main 开发，合并需用户确认。

## 待确认/验证
本机单用户、单 worker、单执行槽、CREATED 作为待调度状态、默认队列 32、回环 bearer token、SSE DB 重放为本次新增建议。具体版本、锁与恢复机制、性能、真实数据迁移、安全及原有实现兼容性均待验证。未访问本地源码，不假设 V0.3 已实现。方案不承诺多机高可用、任意点无损恢复或外部副作用 exactly-once。

统一设计包：前序设计见 [统一索引](../INDEX.md)。本阶段文档已位于对应目录，无需再次解压历史包。
