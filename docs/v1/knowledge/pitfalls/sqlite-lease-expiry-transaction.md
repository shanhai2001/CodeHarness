# SQLite 事务内租约也可能过期

- 分类：可靠性陷阱；关键词：SQLite、租约、epoch、事务、回滚。
- 环境：2026-12-02，SQLAlchemy 2.x、aiosqlite、SQLite，macOS ARM64；状态：verified（测试路径）。
- 关联：P1-07，`src/codeharness/infrastructure/persistence/tool_records.py`。

## 现象与根因

SQLite 写锁防止并发写者修改租约，但不阻止数据库时钟前进。仅在事务开始时验证 owner、epoch 和有效期，无法证明后续提交时租约仍有效。对外操作仍与数据库不具原子性；事务栅栏不是外部操作沙箱。

## 方案与验证

工具记录事务在写入前取得锁并验证租约，事务退出前再次使用数据库时钟验证同一栅栏；失效抛错使整个事务回滚。`tests/integration/test_tool_record_expiry.py` 使用真实 SQLite 触发器模拟写入后租约失效，断言 PREPARED 记录不提交；同时保留跨进程未知副作用测试。

## 失败尝试与适用范围

此前工具记录事务只在开始检查，代码检查发现时间推进窗口；本次没有声称生产故障。适用于本地 SQLite 业务事务，不能保证外部命令恰好执行一次。L1：本条记录；L3：故障注入回归。租约写入的新事务应复核提交边界。
