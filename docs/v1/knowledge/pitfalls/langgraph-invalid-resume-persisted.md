# LangGraph 无效恢复输入可能留在检查点

- 分类：框架陷阱；关键词：LangGraph、interrupt、resume、checkpoint、输入校验
- 环境：2026-12-02，LangGraph 1.2.25、langgraph-checkpoint-sqlite 3.1.3，Python 3.10.22 和 3.14.10，macOS ARM64。
- 状态：verified（下述测试路径）；关联 P1-07。

## 现象与证据

真实 SQLite 检查点、独立进程和单个交互节点下，启动后使用不符合单选选项的答案恢复。节点校验失败后，再以正确答案恢复同一 thread，节点仍因无效答案失败。测试 `tests/integration/test_question_checkpoint.py::test_invalid_resume_can_persist_and_must_not_be_blindly_retried` 在两个列出的 Python 版本通过。

## 根因与限制

观察表明，受测框架路径保留了首次恢复输入或与其相关的待执行记录；本次未深入确认框架内部写入顺序，不推断其他版本、检查点后端或图形状均相同。不能假定再次调用 `Command(resume=...)` 能覆盖失败输入。

## 处理和预防

可信 Service 必须在提交恢复前校验交互身份、答案及业务状态；节点恢复后仍独立校验，防止不一致输入继续执行。恢复失败时安全停止并要求对账，不盲目重复恢复或宣称能自动修复；跨库事务仍需单独处理。当前节点与仓储是原语，完整 Service 防护和对账尚未接入。

## 验证及失败尝试

独立进程先运行 start、bad、resume：两个版本均观察到 bad 和随后的 resume 返回失败；另一个独立数据库验证合法 start、resume 成功。执行 `python -m pytest -q tests/integration/test_question_checkpoint.py`：两版本各 2 项通过，3.14 有 17 条上游 LangSmith 弃用警告。首次尝试在无效答案后直接重新提交正确答案失败，促成本条记录及回归测试。

## 生命周期

L1：知识记录；L3：真实跨进程回归。依赖升级后重新验证；不得据此认定所有恢复失败均由同一原因引起。

## 门控与失败标记补充

在 P1-07 接入严格检查点门控时，初版拒绝框架写入的异常对象，导致无效恢复后的 `__error__` 写入未保存，读取图状态可能误判为干净等待点。修复为对错误通道写入固定的脱敏失败标记，保留失败可见性且不持久化异常原文；其他不受支持类型仍拒绝。`tests/unit/test_checkpoint_resources.py::test_checkpoint_guard_persists_sanitized_error_marker` 验证含测试密钥的异常未写入 SQLite，`tests/integration/test_checkpoint_view.py` 验证失败检查点被拒绝。该策略依赖受测 LangGraph 写入通道语义，升级时必须重新验证。
