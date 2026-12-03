# 工程知识沉淀规范

知识目录按需创建：`troubleshooting/`（故障排查）、`best-practices/`（最佳实践）、`pitfalls/`（框架陷阱）、`research/`（技术调研）、`guides/`（操作指南）。不创建无意义空目录。

流程：检索已有知识 → 复现/调查 → 修复 → 验证 → 判断复用价值 → 更新条目和 INDEX → 随相关代码提交。未验证的结论标记 hypothesis 或 partial，不得作为已验证经验。可将重要经验转化为回归测试或 lint 规则。

文件名使用英文 kebab-case，例如 `troubleshooting/sqlite-database-locked.md`（仅命名示例，不代表已发生）。单篇聚焦一个问题。架构决策写 ADR，不重复维护多份权威内容；设计文档描述现行行为，知识条目解释背景和排查过程。不得存储秘密或敏感原始日志。

## V1.6 失败学习与开源复用
优先试用 [Compound Engineering](https://github.com/EveryInc/compound-engineering-plugin) 的 ce-compound；先验证当前客户端兼容性、实际路径、权限与数据外发行为，未验证不自动安装。以本仓库 knowledge/ 为权威目录，若 Skill 默认输出 docs/solutions/，经审查后归档或链接到 INDEX，避免维护重复权威副本。不可用时手动执行模板。新增 failures/ 分类按需创建。
失败记录包括尝试方案、失败条件、证据和未确认假设；禁止将局部失败泛化为永久禁令。四级沉淀：L1 知识、L2 规则/Skill、L3 回归测试、L4 强制 Hook/CI/机制；按影响及复发风险选择，非每条都升级。规则或机制提升须测试、审查并记录 ADR（涉及架构时）。
