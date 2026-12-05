# CodeHarness 工程知识索引

本目录记录开发过程中发现的问题、陷阱、技术决策和最佳实践。

## Web 前端

- [无项目会话与 SQLite 迁移](standalone-chat-migration.md) - 会话可不绑定工作空间时的持久化兼容
- [目录选择器请求路径](directory-picker-api.md) - 避免 API 前缀重复及异步目录请求乱序
- [Web 请求恢复机制](web-request-recovery.md) - 处理网络中断、超时和状态未知场景的设计与实现

## 待补充

- Bug 和陷阱
- 复杂排查案例
- 技术调研结果
- 架构决策记录（ADR）

---

**如何记录**：
1. 遇到重要问题或做出关键决策时，创建新的 Markdown 文件
2. 文件名使用 kebab-case，例如 `tool-execution-idempotency.md`
3. 在此索引中添加一行链接和简短说明
4. 与代码修复/实现一起提交
