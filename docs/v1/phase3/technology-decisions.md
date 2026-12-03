# V0.3 技术决策与取舍（待实施验证）

编号 P3-ADR 为阶段补充，不与基线 ADR-001～026 及 V0.2 编号冲突；正式合并时按项目规则登记。
| ID | 采用 | 备选/放弃 | 原因与代价 | 重新评估条件 |
|---|---|---|---|---|
| P3-ADR-01 | Agent Skills SKILL.md | 自研 DSL、绑定某 CLI 私有格式 | 可移植；客户端差异需适配 | 核心功能无法表达 |
| P3-ADR-02 | 安全 YAML + 规范校验器（可用时） | 自研 YAML 解析器 | 减少重复开发；需限制资源和依赖 | 安全/平台验证失败 |
| P3-ADR-03 | 官方 MCP Python SDK | 手写 JSON-RPC、完整第三方 Agent SDK | 保持 Runtime 控制；SDK 生命周期需验证 | SDK 不能满足安全/兼容性 |
| P3-ADR-04 | stdio + Streamable HTTP | 旧 SSE、全传输一并实现 | 覆盖主要场景；旧 server 暂不支持 | 真实需求和安全方案存在 |
| P3-ADR-05 | 复用 HookManager + 受控 command | 自研复杂插件系统、任意 import | 保持简单确定性；脚本信任成本 | 有真实插件生态需求 |
| P3-ADR-06 | 每 run 工具快照 | 调用时实时覆盖 registry | 恢复和授权可核对；热更新延迟 | 多 Agent 动态调度需求 |
| P3-ADR-07 | 远程 JSON Schema 校验 + Pydantic DTO | 动态生成所有 Pydantic 模型 | 保留协议约束；部分 schema 可能不兼容模型 | 实际模型支持扩展 |
| P3-ADR-08 | 默认关闭 MCP/外部 Hook | 自动扫描启动项目配置 | 减少隐式执行；首次需授权 | 安全安装和隔离成熟 |
| P3-ADR-09 | 不引入完整沙箱、OAuth 服务 | Docker 强制依赖、自动 OAuth | 维持 CLI 独立运行；范围受限 | 用户需要不可信扩展、OAuth server |
| P3-ADR-10 | 复用 V0.2 Memory/Context | 另建 Skill/MCP 专属记忆库 | 避免重复与冲突；需预算协调 | 已有抽象不能覆盖实测需求 |

已确定的基础技术：Python、uv、LangGraph、SQLite、SQLAlchemy/Alembic、Mem0 + Milvus Lite、OpenAI SDK、Typer/Rich/prompt_toolkit。V0.3 不重新选型。SDK 精确版本、支持的 schema 方言、平台、依赖与实际性能由 PoC 决定；若硬门槛失败不得默认降级绕过安全。所有新增决策均为本阶段设计建议，尚未由真实运行验证。
