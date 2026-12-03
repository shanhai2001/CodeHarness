# Python 3.10 异步图的 interrupt 上下文

- 分类：框架陷阱
- 模块 / 关键词：LangGraph、interrupt、RunnableConfig、Python 3.10、contextvars
- 日期 / 适用版本 / 环境：2026-12-02，LangGraph 1.2.25、langgraph-checkpoint-sqlite 3.1.3、Python 3.10.22，macOS ARM64
- 状态：verified（受测版本及测试路径）
- 关联工作包、文件、已有 commit 或 ADR：P1-07，`src/codeharness/agent/runtime/interrupt.py`

## 现象与影响

在 Python 3.10 的异步 StateGraph 节点直接调用 `interrupt`，会因 runnable 上下文缺失而失败，等待点无法保存。

## 复现步骤和证据

使用真实 AsyncSqliteSaver 和异步图，启动进程调用 `graph.ainvoke`。节点直接调用 `interrupt` 时出现 `RuntimeError: Called get_config outside of a runnable context`；Python 3.14 的相同路径通过。

## 根因（区分已证实与推测）

受测 LangGraph 异步 runnable 在 Python 3.10 路径未将子 runnable 配置设置到节点可见上下文。代码与异常支持该判断；不推断所有历史版本行为。

## 解决方案与取舍

节点接收框架注入的 `RunnableConfig`，调用项目 Runtime 适配边界 `request_interaction`，该边界临时设置并在退出时恢复 runnable 配置上下文。此方法依赖 LangChain 配置上下文接口，升级依赖时必须重跑真实重启测试。中断前仍不得产生不可安全重放的副作用；恢复值必须另行校验和授权。

## 验证命令及真实结果

`python -m pytest -q tests/unit/test_checkpoint_resources.py`：Python 3.10.22 中 3 项通过，包括独立进程写入检查点后退出、另一进程恢复。该测试使用临时 SQLite，没有连接外部服务。

## 预防措施与回归测试

`tests/unit/test_checkpoint_resources.py::test_checkpoint_survives_process_restart_and_resumes` 保留最低 Python 版本回归；P1-07 仍需完成真实交互业务流程和崩溃对账测试。

## 适用范围、限制及相关文档

仅适用于列出的版本及异步图调用路径。框架配置类型和上下文变量只在 Runtime 适配边界使用，不能泄漏到公共 contracts。

## 失败尝试（如适用）

- 异步节点直接调用 interrupt：Python 3.10 失败，错误见上；Python 3.14 测试通过。
- 改为同步节点但仍从异步图调用：Python 3.10 仍报相同上下文缺失；未解决传播问题。

## 预防与生命周期

L1：本条知识。L3：双版本跨进程恢复测试。L2/L4：未新增独立规则或 Hook；依赖变更时复核。
