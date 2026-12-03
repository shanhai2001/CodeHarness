# 产品需求 PRD

## 产品定位

CodeHarness 是独立 Coding Agent，以 CLI 为原生交互入口，Web 为可选客户端。直接接入模型，而非包装其他 Coding Agent CLI。核心能力可以供未来 IDE、工作流与多 Agent 系统复用。

## 已确定的约束

- Python + LangGraph StateGraph；React + TypeScript + Vite 独立仓库。
- 五层：Interaction、Agent、Context、Hook、Workspace。公共契约与基础设施不计为业务层。
- CLI 不依赖 FastAPI、Node.js 或 Web UI 运行。
- SQLite 本地持久化；运行状态与工作空间状态分离。
- 默认不向业务仓库写入 Agent 配置、日志或会话数据。
- 面向接口扩展，但只实现当前实际需要的能力。

## V0.1 必须交付

| ID | 需求 | 验收 |
|---|---|---|
| R01 | CLI 多轮会话、非交互执行 | 从任意合法项目目录启动；无 Web 服务依赖 |
| R02 | 模型适配 | 一个真实可配置的 tool-calling 模型与一个测试替身 |
| R03 | 自主工具循环 | 在测试项目内读取、搜索、精确编辑并执行测试 |
| R04 | Context Builder | 保留结构化消息、工具关联；预算不足时明确停止而非静默截断 |
| R05 | AskUser | 支持单选、多选、文本；审批独立语义 |
| R06 | 检查点与恢复 | 退出进程后恢复等待用户的 run，不重复已确认完成的工具 |
| R07 | 权限与执行边界 | 路径越界拒绝；写入及命令受策略约束；无可靠隔离时禁用 Shell 或明确受信任执行 |
| R08 | 事件与取消 | 模型流式输出、工具事件、最终状态；取消能停止受管进程 |
| R09 | 数据持久化 | 查询历史会话、运行状态与工具记录 |
| R10 | 工程可验证性 | 单元、契约、集成、CLI E2E 测试；依赖规则检查 |

## 不属于 V0.1

Web 界面、常驻服务、多客户端接管、自动压缩、长期 Memory、Skill/MCP 完整接入、容器/远程执行、多 Agent、可视化工作流。保留扩展边界，不提供空壳功能或虚假开关。

## 最终愿景

单 Agent 可靠执行 → Context Engineering → Harness 扩展 → Agent Service → Web → 多 Agent/长任务调度 → 工作流。工作流调度与单 Agent 循环分离，未来长任务可以跨多个 run、session、workspace 执行。
