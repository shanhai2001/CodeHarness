# CodeHarness V0.6 详细开发方案

**主题：Multi-Agent / Task Planning / Parallel Scheduling / Git Worktree**　设计日期：2026-12-03。

继承 V1.9、V0.2～V0.5。目标是将长开发任务拆成有依赖的子任务，使用不同角色的内置 Agent 并行执行，隔离工作区，持久化进度，人工介入，集成审查与验收。保留独立 CLI、SQLite、LangGraph、Mem0/Milvus Lite、Skill/MCP/Hook、REST/SSE 和双仓库。无 Docker 强制依赖。V0.7 通用工作流编排、外部 Coding CLI 适配、分布式执行暂不在范围内。

## 阅读顺序
- [总体架构](architecture.md)
- [任务拆分](planning.md)
- [角色与上下文](roles-and-context.md)
- [调度](scheduler.md)
- [Worktree](worktree.md)
- [集成发布](integration.md)
- [恢复与安全](recovery-security.md)
- [持久化与协议](persistence-config-events.md)
- [CLI/API/Web](api-cli-web.md)
- [技术取舍](technology-decisions.md)
- [开发路线](roadmap.md)
- [评估](evaluation.md)
- [逐工作包提示词](agent-instructions.md)
- [参考资料](references.md)

## 使用方式
将 docs/phase6/ 复制到核心仓库 docs/，前端仓库保留相同版本的专项设计与真实发布契约。先确认 V0.5 已验收，从 P6-01 开始；逐工作包分支、增量提交、人工合并。

## 自主补充与限制
默认显式开启多 Agent、2 个执行槽、16 个任务、计划人工确认、两次 attempt、两次重规划、独立子 Run、专用集成分支、仅受控快进发布、Worktree 默认人工清理；均为建议实施策略，P6-01 结合真实代码确认。V0.6 的 Task DAG 不是通用 Workflow Engine。没有真实 OS 沙箱时禁止默认并行 arbitrary trusted shell；Worktree 不等于沙箱。未访问本地业务源码，未安装依赖或执行运行时测试；实际接口、迁移和并发性能待 PoC。所有量化指标为建议目标。

统一设计包：前序设计见 [统一索引](../INDEX.md)。本阶段文档已位于对应目录，无需再次解压历史包。
