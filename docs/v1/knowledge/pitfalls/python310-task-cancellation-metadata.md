# Python 3.10 跨任务取消可能丢失异常附加字段

- 分类：框架陷阱与恢复语义
- 模块 / 关键词：asyncio、CancelledError、任务取消、未知副作用
- 日期 / 适用版本 / 环境：2026-12-02；Python 3.10.22 和 3.14.10；macOS ARM64。
- 状态：verified（限以下测试场景）
- 关联：P1-04，`src/codeharness/agent/tools/executor.py`，`tests/unit/test_tool_executor.py`。

## 现象与影响

自定义 `CancelledError` 子类带有副作用和审计状态字段，但从已取消的 `asyncio.Task` 跨任务等待时，本机 Python 3.10 测试收到普通 `CancelledError`，附加字段不可依赖。仅靠异常附加字段会丢失执行是否可能产生副作用的信息。

## 复现步骤和证据

运行统一执行器的取消测试：原断言依赖捕获自定义取消异常。Python 3.14 通过，Python 3.10 完整测试失败并显示普通 `asyncio.exceptions.CancelledError`。失败发生在受管工具已经启动后的取消路径。

## 根因

观测到跨 `asyncio.Task` 的取消异常传播行为随运行版本不同；未深入证明该行为在所有 Python 版本和任务组合中都相同。

## 解决方案与取舍

继续传播 `CancelledError`，并在执行器内按调用 ID 保留有界的取消结果；调用方可读取是否存在未知副作用及审计是否不可用。该记录仅限当前进程与执行器生命周期，不提供崩溃恢复。

## 验证命令及真实结果

Python 3.10.22 和 3.14.10 的 `pytest -q` 各 261 项通过。测试包括处理器开始前与开始后的取消，分别核对无副作用和状态未知。

## 预防措施与回归测试

不要依赖取消异常子类上的额外字段跨任务传播；`tests/unit/test_tool_executor.py` 保留两个真实异步取消路径。

## 适用范围、限制及相关文档

仅验证本项目所测 macOS 和 Python 版本；持久化工具记录与重启恢复仍属于 P1-07。

## 失败尝试

初版只读取自定义 `CancelledError` 附加字段；Python 3.10 全套运行失败（259 项通过、1 项失败），补充独立状态查询后通过。

## 预防与生命周期

已记录回归测试及契约；Python 运行时变更后可重新验证，不将本地内存状态视作持久恢复。
