# 运行时初始化期间取消未产生终态

- 分类：可靠性；模块 / 关键词：AgentService、取消、初始化、SQLite。
- 日期 / 适用版本 / 环境：2026-12-02，P1-07，Python 3.10/3.14。
- 状态：verified；关联工作包：P1-07。

## 现象与影响

新运行在可信运行时工厂尚未返回时被取消，服务返回后运行仍处于 CREATED，订阅者无法收到终态。

## 复现步骤和证据

在真实 Service 和 SQLite 测试中让工厂等待，再取消运行；修复前 `test_service_runs_asks_resumes_and_cancels_waiting[cancel_starting]` 断言 CANCELLED 时得到 CREATED。

## 根因

取消处理依赖运行时对象提供清理结果；工厂尚未返回时没有运行时对象，因此没有写入取消事件。

## 解决方案与取舍

新运行调用运行时前取消时，可信工厂退出后使用当前租约写入取消终态。进入运行时后的取消仍需要确认清理；不将未知副作用当作已撤销。

## 验证命令及真实结果

Python 3.10/3.14 全套 `python -m pytest -q` 各 390 项通过；3.14 有 17 条上游 LangSmith 弃用警告。真实 Service 测试同时检查状态和终态事件。

任务甚至尚未进入协程时，异常处理不会运行；Service 记录任务是否开始，并在同一事件循环片段中判断和取消，随后以租约写入终态。主动取消和服务关闭均覆盖；恢复任务若尚未开始，按持久状态取消等待或运行。

## 预防措施与回归测试

`tests/integration/test_agent_service.py` 的 `cancel_starting` 、`cancel_preflight` 、`cancel_event` 和 `cancel_event_committed` 分别覆盖工厂初始化、所有权预检和启动事件保存期间的取消。

## 适用范围、限制及相关文档

还覆盖运行时开始前的所有权、检查点预检和启动事件保存期间的取消；恢复路径、运行时内部取消及无法确认清理时仍需保守处理。
