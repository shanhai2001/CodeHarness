# LangGraph 执行继承外部追踪上下文

- 分类：框架陷阱
- 模块 / 关键词：LangGraph、LangSmith、tracing_context、上下文继承
- 日期 / 适用版本 / 环境：2026-12-02，LangGraph 1.2.25、LangSmith 0.16.3，macOS ARM64、Python 3.14
- 状态：verified（上下文传播与抑制）；外部发送行为未验证
- 关联工作包、文件、已有 commit 或 ADR：P1-06，`src/codeharness/agent/runtime/runner.py`

## 现象与影响

框架运行可能继承调用方开启的 LangSmith 追踪上下文。对不应默认外发的模型输入和工具结果，这产生潜在外发风险；本次没有向外部追踪服务发送数据，也未验证实际发送路径。

## 复现步骤和证据

在启用 `tracing_context(enabled=True)` 的父上下文中运行图，在模型提供者中检查 `get_tracing_context()`。执行器在创建图任务时显式设置 `enabled=False`，测试观察到节点内该值为 False。

## 根因（区分已证实与推测）

LangSmith 的追踪设置通过上下文传播。图节点可以继承父上下文；具体环境变量和远端采集行为未在本次验证。

## 解决方案与取舍

在创建图任务时使用 `tracing_context(enabled=False)`，阻止继承启用状态；后续如需外部追踪，须另行设计和授权。该设置不代替日志和结构化事件的脱敏。

## 验证命令及真实结果

`python -m pytest -q tests/unit/test_runtime_runner.py`：在 Python 3.14 环境中 16 项通过，含 `test_graph_does_not_inherit_external_tracing_context`。实际外部发送未测试。

## 预防措施与回归测试

运行器保留上下文隔离及上述回归测试；依赖升级时重新验证。

## 适用范围、限制及相关文档

只覆盖当前受管执行图及所列版本，不对其他框架调用或单独配置的回调作保证。见 `docs/design/security.md`。

## 失败尝试（如适用）

无。

## 预防与生命周期

L1：本条经验。L3：运行器回归测试。L2/L4：未新增独立规则或强制 Hook；依赖升级时复核。
