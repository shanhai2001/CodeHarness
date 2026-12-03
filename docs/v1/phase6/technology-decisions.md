# V0.6 技术取舍（建议 ADR，非已验证实现）
| 编号 | 采用 | 备选及不采用原因 | 代价/复审条件 |
|---|---|---|---|
| P6-ADR-01 | 原 LangGraph StateGraph 每 child 独立 Run | 全局 Send/subgraph 承载所有任务：业务调度、Git 副作用、独立 UI 恢复仍需额外机制 | 多 Run 投影复杂；纯短时推理 fan-out 可重新评估 Send |
| 02 | 持久化有限 Task DAG + 原 RunScheduler | Celery/Temporal/Redis：额外服务与迁移 | 自维护小型状态机；出现分布式需求复审 |
| 03 | 单宿主 asyncio 有界并行 | 多 worker/多进程直接共享 DB：所有权冲突 | 单机吞吐上限；真实压测后调整 |
| 04 | 结构化计划+确定性校验+人工确认 | 全自主递归拆分：不可控返工 | 人工成本；以拆分数据集验证 |
| 05 | Git CLI + Worktree | 全量 clone / libgit2：重复存储或兼容复杂 | 共享 refs 与 Git 配置风险；需隔离时考虑独立 clone/沙箱 |
| 06 | 按任务独占 Worktree + 写集互斥 | 共享目录并发写：易冲突 | 磁盘与调度成本；只读可共享快照 |
| 07 | integration branch 串行集成 | 自动 merge main：越过验收 | 集成瓶颈；规模扩大再研究 merge queue |
| 08 | 独立角色 revision 与上下文 | 单一共享消息历史：污染与竞态 | Handoff 摘要成本；评估遗漏率 |
| 09 | SQLite 增量迁移 | PostgreSQL：违背本地轻量基线 | 单写者；压力测试后复审 |
| 10 | Mem0 单宿主持有 | 每 Agent 独立共享文件实例：锁冲突 | 并发吞吐需实测，必要时串行 |
| 11 | group SSE + child Run SSE | WebSocket / 全局广播：新协议与数据暴露 | 多游标；超过连接上限再优化 |
| 12 | 复用 Hook/权限及显式沙箱边界 | 把 Worktree 当安全沙箱：错误保证 | 无沙箱限制并行 shell；按需选型 |
| 13 | 固定多 Agent 协议 | 直接实现通用 Workflow DSL：与 V0.7 重叠 | 编排不自由，V0.7 扩展 Coordinator 接口 |
| 14 | 内置 Runtime 角色 | AutoGen/CrewAI/外部 CLI：另建执行与权限体系 | 若用户需求转为外部 CLI 编排，再做适配 ADR |

LangGraph 官方支持 Send 并行和 subgraph checkpoint，但不等于跨 Git Worktree 的持久业务调度；此处复用执行图而不是框架替换。Python asyncio 取消语义与 Git porcelain 均需版本 PoC。所有 ADR 在 P6-01 审查，若变更已确认基线必须先征求用户授权。
