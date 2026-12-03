# CodeHarness 统一设计索引（V1.10）

本索引对应 V1.10 总体设计与 V0.1～V0.7 专项方案；V0.8、V0.9、V1.0 只有总体规划。设计版本与软件版本不同。所有工作包、测试指标和候选接口均是设计，不代表实现完成。

## 阅读入口

- [工程约束](../AGENTS.md)（已有仓库以合并后生效的规范为准）
- [总体设计说明](../README.md)
- [产品需求](requirements.md)、[总体架构](architecture/system.md)、[技术选型](architecture/technology_choices.md)
- [产品路线](roadmap/product-roadmap.md)、[ADR](adr/decisions.md)、[进度模板](progress/STATUS.md)、[知识索引](knowledge/INDEX.md)

| 软件版本 | 范围 | 实施入口 | 状态 |
|---|---|---|---|
| V0.1 | Agent Runtime | [phase1](roadmap/phase1.md) | 详细设计 |
| V0.2 | 上下文工程 | [阶段入口](phase2/README.md) · [工作包](phase2/roadmap.md) · [Agent 指令](phase2/agent-instructions.md) · [验收](phase2/evaluation.md) | 详细设计 |
| V0.3 | Skill / MCP / Hook | [阶段入口](phase3/README.md) · [工作包](phase3/roadmap.md) · [Agent 指令](phase3/agent-instructions.md) · [验收](phase3/evaluation.md) | 详细设计 |
| V0.4 | 服务化 | [阶段入口](phase4/README.md) · [工作包](phase4/roadmap.md) · [Agent 指令](phase4/agent-instructions.md) · [验收](phase4/evaluation.md) | 详细设计 |
| V0.5 | Web UI | [阶段入口](phase5/README.md) · [工作包](phase5/roadmap.md) · [Agent 指令](phase5/agent-instructions.md) · [验收](phase5/evaluation.md) | 详细设计 |
| V0.6 | 多 Agent | [阶段入口](phase6/README.md) · [工作包](phase6/roadmap.md) · [Agent 指令](phase6/agent-instructions.md) · [验收](phase6/evaluation.md) | 详细设计 |
| V0.7 | 工作流 | [阶段入口](phase7/README.md) · [工作包](phase7/roadmap.md) · [Agent 指令](phase7/agent-instructions.md) · [验收](phase7/evaluation.md) | 详细设计 |
| V0.8 | 外部 Agent | [产品路线](roadmap/product-roadmap.md) | 总体规划 |
| V0.9 | 高级 Runtime | [产品路线](roadmap/product-roadmap.md) | 总体规划 |
| V1.0 | 正式发布 | [产品路线](roadmap/product-roadmap.md) | 总体规划 |

## 跨阶段解释规则

- V1.10 / ADR-027 只覆盖旧远期路线；V1.9 Git 规范、V1.8 Mem0 + Milvus Lite 决策继续有效。历史 V1.9 引用保留其决策来源含义，不是要求回退。
- V0.1～V0.3 的独立 CLI 与单执行槽基线保留；V0.4 引入服务宿主，V0.6 才扩展有界并行。禁止把远期设计提前实现。
- V0.7 工作流协调器复用 V0.6 TaskCoordinator；外部 Coding CLI 在 V0.8 规划内，完整沙箱和远程执行在 V0.9。Worktree 不是沙箱。
- 阶段增量仅在对应阶段生效；实际代码与发布契约须先核对，未获授权的冲突不自行裁决。安全强制约束不可被候选方案放宽。拟议 ADR 编号以实际仓库为准。
- SQLite 是业务关系数据库及 checkpoint 方案；Milvus Lite 是向量后端，不与关系数据库选择矛盾。
- 所有专项性能目标、依赖和 PoC 尚待验证。详见 [合并说明](MERGE-NOTES.md)。

## 文档导入

新项目可采用本包的根目录结构；已有项目先检查 Git 状态并创建/复用 `docs/unified-design-v1.10` 分支，将新文件加入、同名文件逐个 diff 合并。不要覆盖现有 README、AGENTS、STATUS、CHANGELOG、知识记录、ADR 或实际契约。前端仓库只同步相关专项与实际发布契约。不得自动合并 main。
