# 给 Coding Agent 的 V0.3 开发提示词

## 公共前缀（每次工作包都使用）
你负责 CodeHarness V0.3。阅读当前仓库 AGENTS.md、STATUS、知识索引、V1.9/V0.2 实际基线及 docs/phase3/roadmap.md。核对真实代码、Git 状态、前置工作包与当前分支。仅实现指定工作包，不在 main 开发，不覆盖用户改动，不自动 stash/push/merge/rebase。已有任务分支则复用；新分支基于已确认 SHA。所有新增依赖锁定并验证，优先复用成熟组件。默认禁止未授权网络和宿主执行，必须保留强制安全策略；不要把 cwd 当沙箱。先测试负例与契约，完成有效进展自动本地提交；复用经验 Skill 或手动沉淀失败尝试、证据及适用条件，更新进度与必要 ADR。真实报告分支、基线 SHA、Commit SHA、测试命令、结果、阻塞、待合并状态。遇到设计冲突先记录，不擅自修改核心架构。未经确认不得合并 main。

## P3-01 基线审查与契约冻结
本次仅执行 P3-01，使用分支 `chore/P3-01-baseline`，确认前置 V0.2。

交付要求：核对实际 V0.2 代码、测试、迁移、配置和 API；记录基线 SHA、平台、依赖、功能开关；冻结测试语料、风险矩阵、预算和性能基线。

验收要求：现有确定性回归全通过；若前置未完成或接口冲突则停止，提交差异与解决建议。

参考 roadmap、相关专项设计及 evaluation；不要提前实现后续工作包。报告未执行测试与风险。

## P3-02 扩展信任与注册基础
本次仅执行 P3-02，使用分支 `feat/P3-02-extension-contracts`，确认前置 01。

交付要求：复用 ToolProvider/ContextProvider/Hook；实现授权、scope、fingerprint、快照及撤销；配置和必要迁移；旧数据兼容。

验收要求：未授权不加载或启动；同名冲突拒绝；快照确定性；旧 session 可读；撤销生效。

参考 roadmap、相关专项设计及 evaluation；不要提前实现后续工作包。报告未执行测试与风险。

## P3-03 Skill 发现与校验
本次仅执行 P3-03，使用分支 `feat/P3-03-skill-catalog`，确认前置 02。

交付要求：安全 YAML、目录扫描、标准 metadata、大小限制、信任清单、CLI list/show/validate。

验收要求：标准样例通过；非法 YAML、路径逃逸、冲突和资源上限负例通过。

参考 roadmap、相关专项设计及 evaluation；不要提前实现后续工作包。报告未执行测试与风险。

## P3-04 Skill 激活与渐进式加载
本次仅执行 P3-04，使用分支 `feat/P3-04-skill-activation`，确认前置 03。

交付要求：SkillProvider、activate_skill、read_skill_resource、手动激活、预算、恢复与版本检测。

验收要求：仅注入相关正文；脚本不自动执行；压缩/重启保留引用；修改后重新授权。

参考 roadmap、相关专项设计及 evaluation；不要提前实现后续工作包。报告未执行测试与风险。

## P3-05 MCP SDK PoC
本次仅执行 P3-05，使用分支 `experiment/P3-05-mcp-sdk`，确认前置 02。

交付要求：隔离环境验证 stdio、HTTP、版本协商、分页、取消、SDK 清理、schema、远端认证与 endpoint 安全；锁定稳定版本。

验收要求：PoC M01–M12 记录实际结果；安全门槛失败不启用相应 transport；不得绕过 SDK 限制。

参考 roadmap、相关专项设计及 evaluation；不要提前实现后续工作包。报告未执行测试与风险。

## P3-06 MCP 连接与发现
本次仅执行 P3-06，使用分支 `feat/P3-06-mcp-connections`，确认前置 05。

交付要求：ConnectionManager、可信配置、会话生命周期、工具快照、健康/降级、关闭；先 stdio 后 HTTP。

验收要求：无授权不启动/连接；分页有界；多轮复用、异常关闭、取消和资源测试通过。

参考 roadmap、相关专项设计及 evaluation；不要提前实现后续工作包。报告未执行测试与风险。

## P3-07 MCP 工具、资源和 Prompt
本次仅执行 P3-07，使用分支 `feat/P3-07-mcp-tools`，确认前置 06。

交付要求：ToolProvider、schema 校验、名称映射、统一 journal、审批、资源/prompt 按需加载、漂移检测。

验收要求：所有调用经统一执行器；拒绝零调用；UNKNOWN 不重试；低信任输出；恢复与权限测试。

参考 roadmap、相关专项设计及 evaluation；不要提前实现后续工作包。报告未执行测试与风险。

## P3-08 Hook 生命周期与决策
本次仅执行 P3-08，使用分支 `feat/P3-08-hooks`，确认前置 02。

交付要求：扩展 HookManager、稳定顺序、阻断/观察分类、模型/压缩/工具/run 事件、ASK/MODIFY、审计。

验收要求：DENY 优先，修改后重检；无权限提升；观察失败不改终态；恢复不重复执行。

参考 roadmap、相关专项设计及 evaluation；不要提前实现后续工作包。报告未执行测试与风险。

## P3-09 受控命令 Hook
本次仅执行 P3-09，使用分支 `feat/P3-09-command-hooks`，确认前置 08。

交付要求：可信用户配置、宿主执行授权、JSON 协议、超时/输出/进程清理、持久化记录；默认关闭。

验收要求：未授权零进程；无 shell 隐式执行；超时/非法输出 fail closed；未知副作用停止。

参考 roadmap、相关专项设计及 evaluation；不要提前实现后续工作包。报告未执行测试与风险。

## P3-10 CLI 与运行时综合集成
本次仅执行 P3-10，使用分支 `feat/P3-10-extension-cli`，确认前置 04,07,09。

交付要求：扩展管理命令、可见状态、非交互审批、配置快照、Token 预算、取消与恢复；可选依赖与文档。

验收要求：不启用时原 CLI 独立运行；启用后完整跨模块任务；无新增 Web/API。

参考 roadmap、相关专项设计及 evaluation；不要提前实现后续工作包。报告未执行测试与风险。

## P3-11 系统测试与 V0.3 发布验收
本次仅执行 P3-11，使用分支 `test/P3-11-system-validation`，确认前置 10。

交付要求：全量回归、真实 SDK fixture、真实兼容 Skill、故障注入、权限和性能评估，发布/禁用/迁移说明。

验收要求：评估硬门槛通过；真实测试报告及已知限制；人工确认后合并。

参考 roadmap、相关专项设计及 evaluation；不要提前实现后续工作包。报告未执行测试与风险。
