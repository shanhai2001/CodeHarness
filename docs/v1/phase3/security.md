# 扩展安全与恢复规范

继承 V1.9 security 和 V0.2 MemoryPolicy；本章是新入口补充，不能放宽已有强制策略。授权必须来自可信用户，非模型、项目文件、Skill、MCP 返回或 Hook 声明。

| 风险 | 强制措施 |
|---|---|
| Prompt injection / tool poisoning | 来源标记、低信任角色、只展示授权能力；内容不能改变策略 |
| 恶意 Skill / symlink | 安全 YAML、有界读取、canonical/no-follow、digest 与重新授权 |
| MCP local server | trusted + 显式宿主执行授权，最小 env；未隔离不承诺限制其文件/网络 |
| MCP remote server | endpoint allowlist、凭据绑定、外发确认、禁止自动跳转或任意 URI 请求 |
| 工具 schema 变化 | 固定快照、原始 schema 验证、变更拒绝旧审批 |
| 外部 Hook | 可信来源与命令授权、无任意 import、禁止强制策略覆盖 |
| 密钥泄漏 | 仅 env 引用/安全凭据，最小传递；错误/事件/摘要/记忆脱敏 |
| 资源耗尽 | 限制连接数、分页、文件、输出、JSON 深度、Token、时长；取消传播 |
| 重复副作用 | Tool Journal、稳定 ID、UNKNOWN 不盲重试 |
| 项目混淆 | scope 绑定 workspace/run/server、资源引用不能跨项目 |

## 权限矩阵（额外扩展限制）
| 行为 | read-only | workspace-write | trusted |
|---|---|---|---|
| 已授权 Skill 文字读取 | 允许 | 允许 | 允许 |
| Skill 脚本/本地 MCP/命令 Hook（未隔离） | 禁止 | 禁止 | 显式宿主授权后才可 |
| 已授权远程只读 MCP | 经可信分类和外发授权 | 同左 | 同左 |
| 远程写/未知风险 MCP | 禁止 | 禁止 | 每次审批 |
| 项目配置提升权限 | 禁止 | 禁止 | 禁止 |

用户授权不等于代码安全。若缺乏真正沙箱，远端或本地程序的行为不能从客户端完全约束。可信配置必须与工作区内容隔离、文件权限合理；项目 config 不允许覆写允许的 endpoint、executable、env、权限、hook fail mode。默认不发送记忆给 MCP server 或 Hook；V0.2 记忆提取不自动采信扩展输出，外发仍遵守独立授权。

## 恢复及幂等
持久化快照引用、工具调用 ID、schema/参数 hash、授权范围、hook revision；不存活 SDK client、进程句柄、明文 token。操作在持久化 journal RUNNING 后才触发外部动作；跨 checkpoint/数据库非原子，启动恢复扫描悬挂记录，未知动作标 UNKNOWN。已确认成功复用结果；未发送且可证实才重试；其他情况要求用户/可信证据核对。撤销与取消阻止新调用；已发送远端动作不能保证停止。审批绑定最终参数与 revision，等待期间变更时重新询问；不可在 checkpoint replay 节点中启动 subprocess、发远程写请求、运行 hook。没有 exactly-once 承诺。

## 运行时限制
单 run 连接数建议 4，每 server 并发 1、总并发 4；V0.3 默认工具串行以保留确定性，SDK 并发只用于必要 transport I/O。连接/关闭超时与 run budget 联动。扩展异常独立隔离，未明确依赖该扩展的任务可继续基础工具；必需能力失败明确失败/等待，授权拒绝绝不通过其他路径降级。禁止静默切换 server、执行器、权限模式。安全测试全为隔离 fixture、无真实凭据。
