# 安全、人工介入与信任边界
强制策略 = 用户 grant ∩ workflow workspace scope ∩ frozen role scope ∩ node scope ∩ child group/worktree ∩ tool policy。UI、DSL、Agent 输出、Skill、MCP、Handoff、条件值均不得扩权。导入 YAML/JSON 不启动任何进程；发布仅冻结定义；运行前确认写范围及角色绑定，所有写工具依旧经过 V0.6 管控。禁止自定义 Python/JS/shell 节点、eval/exec、Jinja 等任意表达式、远程 schema、动态 import；模型不能直接创建无限节点或修改已发布定义。审批是明确的用户行为，模型输出 approved=true 不能替代审批记录。命令 Hook/MCP 默认关闭及授权规则不变。

人工介入类型：需求问答（单选、多选、文本）、通用决策、工具审批、计划确认、冲突解决、预算扩大、发布。前两类可作为独立 workflow node；其余由原子系统负责，不通过普通 approval node 绕过。回答绑定 workflow/run/node_execution/iteration/interaction/revision/参数 hash 与权限快照，幂等键相同且内容相同返回原结果，否则 409。过期、取消、旧轮次或角色变更拒绝。用户拒绝操作不产生副作用。多个问题在看板按层级聚合，回答只恢复相应节点，不自动恢复其他节点。审批后仍重新检查当前策略、SHA、能力快照；若失效须重新确认。

工作区：单 repo workflow 不得直接在 main 开发；写操作走 V0.6 integration branch，后续节点只能基于已验收 SHA；Git Worktree 不是 OS 沙箱。无真实沙箱保持任意 trusted shell 并行限制。Workflow 成功不自动 push/merge/delete，最终发布走既有用户审批。权限撤销优先于冻结快照，快照不是永久授权。

数据：独立 Agent State/Checkpoint；模板、输入、输出、artifact 不自动写长期记忆；MemoryPolicy 仍处理证据、秘密、scope。并行分支只读明确绑定的数据，禁止全局可变变量；外部模型及 MCP 数据传输仍需原授权。只暴露授权 artifact ID，不传宿主绝对路径。日志/事件脱敏，不保存模型隐藏推理或密钥。服务继续本地 Bearer/Host/Origin、CORS 白名单，所有 workflow ID 都校验 workspace scope。Web 禁止渲染未消毒 HTML，URL 协议白名单；导入大小、图规模、事件缓冲及请求限额防止资源耗尽。
