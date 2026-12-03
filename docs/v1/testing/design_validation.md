# 本次设计验证记录
已在 Python sqlite3 内存数据库实际执行 schema.sql，建表成功，foreign_keys 已开启，integrity_check 返回 ok。以下负向约束测试均实际触发 IntegrityError：
- 同会话第二个活跃 run
- 非法状态
- 非法 JSON
- 无效外键
- 重复终态事件
- 重复事件序号

未运行应用代码、LangGraph、真实模型、迁移器、沙箱或前端；本包没有实现这些功能。事件 JSON 已解析，未执行完整事件 payload 契约测试。

## V1.6 文档回归检查
本次重新执行原始 schema.sql，10 张表创建成功，integrity_check=ok；事件 JSON 可解析，SQL 和事件 schema 与 V1.5 字节一致；Markdown 相对链接全部存在。上方负向测试为历史设计验证记录，本次未重跑。Alembic 迁移尚未生成或运行，未来 alembic_version 表不包含在原始 DDL 验证中。未安装 SDK、Skill 或记忆框架，未验证运行时安全或真实仓库进度。

## V1.7 文档回归检查
原有 SQL DDL 与事件 Schema 与 V1.6 字节一致；内存 SQLite 建表 10 张，integrity_check=ok；事件 JSON 解析成功。Markdown 相对链接检查通过。未安装 Mem0、未运行集成验证、未验证真实模型或本地仓库进度；V0.1 工作包未改变。

## V1.8 文档回归检查
28 文件保留，原始 SQL、事件 Schema、V0.1 roadmap 字节一致；SQLite 内存建表 10 张，integrity_check=ok；JSON 解析与 Markdown 相对链接检查通过。未安装或运行 Milvus Lite/Mem0，不代表集成、安全或性能验证通过。

## V1.9 文档回归检查
28 份文件保留，SQL DDL 与事件 Schema 保持字节一致；内存 SQLite 建表 10 张、integrity_check=ok，JSON 解析及 Markdown 相对链接检查通过。未运行应用、未验证真实仓库的分支保护或创建实际开发分支；V0.1 九个工作包的功能与验收范围不变，仅增加分支执行规范。
