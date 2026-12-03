# SQLAlchemy 异步引擎缺少 greenlet

- 分类：框架陷阱
- 模块 / 关键词：SQLAlchemy、asyncio、aiosqlite、greenlet
- 日期 / 适用版本 / 环境：2026-12-01；SQLAlchemy 2.0.58，Python 3.14.10，macOS ARM64。
- 状态：verified
- 关联工作包、文件：P1-02，`pyproject.toml`、`tests/integration/test_migrations.py`。

## 现象与影响

异步引擎可创建，但第一次连接时抛出 `the greenlet library is required to use this function`，释放引擎时也可能抛出同一错误。

## 复现步骤和证据

仅声明 `sqlalchemy` 和 `aiosqlite` 后运行 SQLite 异步引擎集成测试，连接失败，其他五项迁移测试通过。

## 根因

当前解析的环境没有安装 SQLAlchemy 异步适配所需的 greenlet；安装普通 SQLAlchemy 和 aiosqlite 不保证该可选依赖存在。

## 解决方案与取舍

声明 `sqlalchemy[asyncio]` 并重新锁定依赖，而非在运行时静默降级到同步驱动。

## 验证命令及真实结果

安装该 extra 后，`pytest -q tests/integration/test_migrations.py` 六项通过，其中包括真实异步连接及资源释放。

## 预防措施与回归测试

集成测试实际连接数据库并在 finally 中释放引擎，避免只测试引擎对象创建。

## 适用范围、限制及相关文档

以上是本机和锁定版本的实测结果；其他平台、Python 版本尚未验证。参考 [SQLAlchemy asyncio 安装文档](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html#asyncio-platform-installation-notes-including-apple-m1)。

## 失败尝试

首次仅安装普通 SQLAlchemy 与 aiosqlite；异步连接失败，修复前未声称该测试通过。

## 预防与生命周期

L1：本条经验；L3：真实异步连接回归测试。未引入新的强制规则或 Hook。未发现已安装并验证兼容的 ce-compound，按项目手动模板记录。
