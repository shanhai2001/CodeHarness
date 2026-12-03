# Python 3.10 CLI 运行中 SIGINT 未持久化取消

- 分类：框架陷阱；模块 / 关键词：asyncio、SIGINT、CLI、取消。
- 日期 / 环境：2026-12-02，macOS，Python 3.10.22 和 3.14.10。
- 状态：partial；关联 P1-08、`tests/integration/test_cli_sigint.py`。

## 现象与证据

离线假模型已开始等待时向真实 CLI 子进程发送 SIGINT，原实现 Python 3.10 返回 130，但业务 SQLite 中 run 仍为 RUNNING；相同测试在 Python 3.14 返回 130 且记录 CANCELLED。

## 原因与处理

推测 Python 3.10 的 `asyncio.run` 信号处理与新版本不同，进程中断导致并发任务清理次序不满足 Service 的取消协议；未对解释器内部所有路径作证明。CLI 等待事件期间在 Python 3.10 注册临时处理器，唤醒事件循环并取消当前任务，让现有 Service 取消流程执行；退出时恢复原处理器。等待输入的持久化中断点另按客户端契约保留。

## 验证及限制

`PYTHONPATH=src:/private/tmp/codeharness-py310-deps PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /private/tmp/codeharness-p107-py310/bin/python -m pytest -q tests/integration/test_cli_sigint.py tests/test_cli_controller.py`：4 项通过；Python 3.14 对应环境同样 4 项通过。测试使用真实子进程和 SQLite，假模型不产生外部副作用；不能据此声称外部操作已撤销。非主线程无法安装信号处理器，其他平台及多次连续信号未验证。

## 失败尝试与预防

直接在控制器、Service 和运行时增加 `KeyboardInterrupt` 捕获后，Python 3.10 真实信号测试仍显示 RUNNING；该尝试已撤回。L1：记录本条；L3：保留真实子进程及持久化终态回归测试。
