# 统一设计包合并说明

来源：`codeharness-design-v1.10.zip`（29 文件）与 `codeharness-v0.7-development-plan-roadmap-update.zip`（115 文件）。保留最新总体设计及各阶段专项正文；将六份阶段 README 移到各阶段目录，改写相对链接与旧归档导入提示。旧版 V1.9 总体快照不再重复保存，原始 ZIP 未修改。未重做技术选型或修改业务代码。

已有项目：先 `git status --short`、`git branch --show-current`，核对用户改动；在已确认基线上创建独立文档分支（或复用已有任务分支）。在仓库外解压，逐个比较同名文件，先加入缺失的 phase2～phase7 目录，再审查总体设计增量。不要使用覆盖式复制、`rsync --delete` 或自动清理。保留真实进度、知识、实际 API/事件契约和迁移。验收后只暂存本次文件并本地提交，等待用户确认合并。

跨阶段核对聚焦产品路线、单宿主与并行、记忆选型、主分支保护、工作流与外部 Agent 范围；不宣称穷尽语义冲突。阶段文件中的历史版本引用是历史决策来源。原有资料中的外部链接未重新联网核验。未访问真实代码仓库，未运行实际软件或集成测试。

## 改写文件

- `AGENTS.md`
- `README.md`
- `docs/phase2/README.md`
- `docs/phase3/README.md`
- `docs/phase3/references.md`
- `docs/phase4/README.md`
- `docs/phase4/agent-instructions.md`
- `docs/phase4/references.md`
- `docs/phase5/README.md`
- `docs/phase5/references.md`
- `docs/phase6/README.md`
- `docs/phase6/references.md`
- `docs/phase7/README.md`
- `docs/phase7/references.md`
