# Hook 生命周期与执行策略

沿用 V0.1 HookManager、MandatoryPolicy，参考 [Claude Code Hooks](https://code.claude.com/docs/en/hooks) 的生命周期思想，不承诺格式兼容。V0.3 增加受控扩展注册和命令 Hook；不引入通用插件框架，不允许模型动态 import Python 代码。

## 事件与可执行决策
| 事件 | 允许行为 | 失败策略 |
|---|---|---|
| session.start / session.end | 观察、审计 | 非关键记录继续；end 尽力执行 |
| run.start / user.prompt.submit | 拒绝、请求确认、附加低信任上下文 | 阻断类失败 fail closed |
| model.before | 拒绝、审查输入/预算；不改系统策略 | 阻断类 fail closed |
| model.after | 观察 usage、结果元数据 | 观察类记录继续 |
| tool.before / permission.request | DENY/ASK/MODIFY/PASS | fail closed |
| tool.after / tool.failed | 观察、附加诊断、阻止后续步骤 | 不撤回已执行副作用 |
| context.before_compact | 拒绝或观察；不可删关键约束 | 阻断类 fail closed |
| context.after_compact | 观察、审计 | 记录继续 |
| run.completed/failed/cancelled | 终态观察、经验提取触发 | 不更改既有终态 |

内部 HookEvent 与公开 AgentEvent 分离，名称实际对照 V0.1/V0.2；终态先持久化再通知，观察失败不将完成改失败。run.start/pre-tool 等阻断事件不在 DB 事务中等待外部命令；等待用户通过既有 LangGraph interrupt 节点，不在 Hook 内直接 interrupt。阻断和观察 handler 分开注册，明确可用事件；观察类不得返回授权决策。

## 调度与合并
固定顺序 priority 升序、注册序号稳定；不并发执行影响授权的 Hook。核心初检失败不进入扩展；任一 DENY 立即拒绝；ASK 累计理由；MODIFY 仅允许修改白名单工具参数，不得修改 tool identity、scope、权限或审批 ID。每次修改后重新做 schema、路径、强制策略和剩余预算校验；所有 Hook 完成后对最终参数重跑相关只读检查，最多 1 轮复核（禁止无限改写，冲突拒绝）。ALLOW 仅等价 PASS，永远不能扩大强制策略。最终 ASK 绑定最终参数摘要，恢复后重新校验和检查撤销，不重复运行有副作用 Hook。观察 Hook 不允许隐式触发 Agent Loop 或递归调用自身；用调用深度/事件 ID 去重。

```python
# 语义伪代码
prepared = validate_and_prepare(call)
mandatory_policy.check(prepared)
proposal = await hook_manager.dispatch_prepared(prepared)
final = revalidate(proposal)
authorization = await runtime_approval_if_needed(final)
mandatory_policy.recheck(final, authorization)
result = await journaled_execute(final)
await hook_manager.observe(result)
```
实际审批由独立图节点完成，不能把上述伪代码直接置入会 replay 的单节点。恢复用稳定 logical event ID + handler revision + input hash 识别；审批与 Hook 结果不能跨 revision 复用。

## Handler 形式
1. 内置 Python handler：受组合根显式注册；只暴露受限 HookContext，禁止第三方配置任意 import。
2. Command handler：用户可信配置、trusted 宿主执行授权，显式 argv、受限 env/cwd/timeout/output；默认关闭。独立于工具命令的授权不可由项目/Skill 获得。仅允许声明为纯检查或观察的脚本；客户端不能证明脚本无副作用，必须信任来源，脚本可能影响宿主。外部 Hook 启动前记录 journal，未知执行结果不重跑；若不能安全恢复则禁用 command handler 的该事件。无需 Docker，但不承诺 OS 沙箱。
3. HTTP、LLM prompt/agent hook、后台 worker：延后，避免额外网络、递归与不确定决策。

## Command Hook 自有协议 v1
stdin 单个 JSON：version/event_id/event_type/run_id/workspace_id/tool_name/argument_hash/允许的脱敏字段；不传完整 transcript、API Key、环境变量。stdout 单个 JSON：`{"version":1,"action":"deny","reason":"policy check failed"}`；可选 patch（仅修改允许字段），context_items（仅允许事件）。退出码 0 + 合法 JSON 才解析；非零、超时、非法 JSON 按 handler fail mode；不宣称兼容 Claude exit 2。stderr 仅脱敏限长诊断。建议 5s/16KiB，每次事件最多 8 handlers，总时长计入 run；超时清理受管进程组，结果未知显式记录。外部脚本执行仍经过强制宿主授权，不能递归触发自身。

## 审计与经验联动
HookExecution(logical_event_id,hook_id,revision,input_hash,status,decision,elapsed,error_code)；不保存敏感原文。V0.2 MemoryManager 继续负责提取和准入，run 结束事件只触发有界、获授权的既有接口；不直接写 Mem0，不在 CLI 退出后承诺后台继续。经验沉淀 Skill 是开发过程规范，不因产品支持 Hook 而自动将 Git 提交或文档更新应用到用户项目。

## 验收
顺序确定、DENY 优先、ASK 参数绑定、修改后二次校验、超时/非法返回 fail closed、观察失败不改终态、审批恢复不重复副作用、hook 递归受限、脚本未授权不启动、终态唯一、撤销即时生效。真实命令 fixture 用临时目录验证，不执行未知第三方脚本。
