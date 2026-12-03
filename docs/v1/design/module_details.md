# 五层模块级详细设计（V0.1）
本文件与 contracts.md、runtime.md 配合使用；下列签名为设计契约，不是已实现代码。公共类型使用不可变 Pydantic 模型或 dataclass；运行时资源不序列化。所有异步方法支持取消；可预期业务失败返回结构化错误，不吞掉 CancelledError。

## Interaction
| 类/文件 | 方法 | 语义 |
|---|---|---|
| AgentService / service.py | create_session(req) -> Session; start_run(req) -> RunHandle; resume_run(req) -> RunHandle; cancel_run(id); get_run(id); subscribe(id, after_sequence) -> AsyncIterator[AgentEvent] | 校验请求、幂等、租约、持久化、运行任务与事件分发；唯一公共序列号分配者 |
| CliApp / cli/main.py | main(); run_interactive(cwd); run_once(req); resume(id) | 调用 Service；不直接调用 graph |
| EventRenderer / cli/render.py | render(event); flush() | 人类可读输出或 JSONL；stderr 诊断 |
| QuestionRenderer / cli/questions.py | ask(question) -> Answer | 单选、多选、自由文本、审批；不自行批准 |

SessionRequest(workspace_id,definition_id,revision,title); RunRequest(session_id,client_request_id,message:Message,overrides); ResumeRequest(run_id,interaction_id,client_request_id,answer); RunHandle(run_id,session_id,status); RunView(handle,usage,error,pending_interaction,last_sequence)。模型覆盖值必须经过授权及配置校验，不能通过请求扩大工具权限。Service 在 async 生命周期内持有任务，订阅取消只释放订阅；CLI 退出必须等待任务结束或明确停在等待点。

## Agent
| 类/文件 | 方法 | 语义 |
|---|---|---|
| AgentDefinition / definition.py | load(config); snapshot() | 固定 revision、模型、权限、提示词、预算；密钥引用不入快照 |
| LangGraphRuntime / runtime/langgraph/runtime.py | execute(req,ctx); resume(req,ctx); cancel(run_id) | 私有 graph 状态映射到公共事件；不直接写客户端 |
| GraphBuilder / graph.py | build(dependencies,checkpointer) | 编译图一次，按 thread_id 隔离状态 |
| ModelRegistry / models/registry.py | register(provider_id,provider); resolve(model_ref) | 配置驱动，不默认指定模型名称 |
| ModelProvider / models/base.py | stream(request) -> AsyncIterator[ModelEvent]; capabilities(model_id) | 规范化流式消息；供应商 metadata 受控保留 |
| ToolRegistry / tools/registry.py | register(tool); discover(provider); resolve(name); definitions(allowlist) | 名称冲突拒绝；每 run 固定工具版本集合 |
| ToolExecutor / tools/executor.py | prepare(call,ctx) -> PreparedCall; authorize(prepared) -> Decision; execute(prepared,authorization) -> ToolResult | 参数校验、授权、记录、执行；人工交互由 runtime 驱动 |
| SessionRepository / sessions.py | create(); get(); list(workspace_id,cursor); archive() | 通过持久化端口，不引用 SQLite 实现 |

ModelRequest(model_ref,messages,tools,max_output_tokens,reasoning,timeout); ModelEvent(kind,content,call_id,usage,finish_reason); ModelCapabilities(context_window,max_output,tools,parallel_tools,streaming,reasoning_options)。模型不支持工具调用则拒绝 Coding 模式；流式工具调用按 index/call_id 聚合，只有完整结束且 JSON/schema 校验成功才执行。网络重试仅在无工具副作用时有限进行，部分输出须发重置/失败事件而非直接拼接。

ToolCall(id,name,arguments); PreparedCall(call,version,canonical_args,argument_hash,workspace_id); Decision(action,reason,approval_scope); ToolResult(status,content,error,artifact_refs,truncated)。授权绑定 run/workspace/tool/version/参数摘要；执行前重新检查路径及策略。ToolContext 包含受限 Workspace 接口、取消信号、预算、IDs，不含全权客户端。JSON schema 校验拒绝未知字段（除非显式声明）。工具失败以 tool result 返回模型；权限失败不得自动升级权限。

### 内置工具 schema（required 字段以 * 标记）
| 工具 | 参数 | 结果 / 约束 |
|---|---|---|
| read_file | path*, offset=0, limit=200 | UTF-8 文本、行号、内容 hash、截断；offset 以行计，0 起始 |
| list_files | path='.', limit=200 | 路径、类型；不递归越界 |
| glob | pattern*, path='.', limit=200 | 根目录直接条目名称匹配；不支持递归模式 |
| grep | query*, path='.', regex=false, limit=100 | 文件、行号、匹配内容；仅支持字面匹配 |
| write_file | path*, content*, expected_hash*（新建时 null） | 新 hash；禁止无条件覆盖已有文件 |
| edit_file | path*, old_text*, new_text*, expected_hash* | 唯一匹配才替换，冲突返回错误 |
| run_shell | command*, cwd='.', timeout_seconds=null | exit_code/stdout/stderr/truncated；默认使用配置的上限；未隔离默认禁用 |
| git_diff | path='.' | 有界 diff；非 Git 项目返回不支持 |
| ask_user | kind*, question*, options（选择时必填） | P1-07 实现，单次结构化回答；专用 interrupt 节点 |

P1-04 的 run_shell 仅支持根目录 cwd，非根目录返回 unsupported；list_files 和 glob 仅支持根目录，grep 仅支持以根目录为起点的有界递归字面搜索；其他路径或正则请求返回 unsupported。平台不能安全实现的能力同样返回 unsupported。

## Context
| 类 | 方法 | 语义 |
|---|---|---|
| ContextProvider | provide(req)->list[ContextItem] | 提供信息、来源、信任级别；无模型执行权限 |
| ContextBuilder | build(req)->ModelRequest | 合并 provider 结果、消息和工具 schema；保护角色与工具配对 |
| TokenBudget | estimate(request,capabilities); fit(items,budget) | 模型级估算，输出预留与安全余量；超限明确失败 |
| PromptProvider | provide(req) | 应用系统策略与 Agent 指令 |
| ProjectProvider | provide(req) | 只读项目规范，有界读取，不升级权限 |
| HistoryProvider | provide(req) | 完整近期消息，保持调用及结果关联 |

ContextRequest(session_id,run_id,workspace_id,definition_revision,history,tools,model_capabilities); ContextItem(id,source,role,trust,priority,required,content,token_estimate,provenance)。历史消息是结构化内容块（text/tool_call/tool_result），不转为一个拼接字符串。第一版不实现自动压缩，预算耗尽返回 CONTEXT_LIMIT；未来加入 CompactionStrategy 及独立摘要存储。

## Hook
HookEvent(type,run_id,tool_call_id,payload); HookResult(action,reason,patch)。HookManager.register(event,handler,priority); dispatch(event,ctx)->HookResult。固定优先级与注册顺序；DENY 优先；MODIFY 后重新校验；ASK 交给 runtime；不允许修改授权上下文或强制策略。PreToolUse 失败默认拒绝；PostToolUse 已发生副作用，只能记录或阻断后续步骤。V0.1 仅内置策略和审计，不执行任意第三方 Hook 脚本。未来生命周期见 security.md 与总体设计。

## Workspace
| 类 | 方法 | 约束 |
|---|---|---|
| Workspace | id, capabilities, filesystem, terminal, search, git | 能力缺失返回 UNSUPPORTED；不假设全部可用 |
| WorkspaceManager | register(root); resolve(id); close() | 明确授权根路径；不自动创建业务目录 |
| FileSystem | read(path,offset,limit); write(req); edit(req); list(path,limit) | 规范化路径、拒绝逃逸、大小限制、预期 hash、原子替换 |
| SearchEngine | grep(req); list(req) | 资源上限、忽略规则、取消、避免符号链接逃逸 |
| Terminal | execute(req)->CommandResult; cancel(id) | 显式 cwd/超时/输出限制；受管进程组清理；安全模式不运行未隔离 Shell |
| GitService | diff(path); status() | 只读、有界；禁用外部 diff 和可能执行的扩展；非 Git 返回明确错误 |

文件安全：路径检查不能单靠 startswith；需要基于目录描述符/no-follow 或等效机制，无法消除竞态的路径拒绝操作。写入同目录临时文件、校验 hash 后原子替换；与外部编辑器并发仍可能存在竞态，必须记录限制。工作空间操作不依赖模型或 LangGraph。

## Infrastructure
Persistence ports: RunRepository.create/get/compare_and_set; ToolExecutionRepository.prepare/mark_running/complete/get; InteractionRepository.create/answer/get_pending; EventStore.append/read_after; MessageRepository.append/list; ArtifactStore.put/get。数据库事务由 repository/unit-of-work 控制，跨 repo 原子操作使用同一事务；不得在事务内等待模型或 Shell。Checkpoint saver 工厂只向 runtime 注入框架对象。bootstrap 使用 AsyncExitStack 或等效方式关闭 DB、SDK、进程资源。

## V1.6 实现细化
- ModelProvider 通过 OpenAI Python SDK 的异步客户端实现首个 OpenAI-compatible adapter，框架类型不泄漏至 contracts。显式 capability 声明、参数差异和 usage 缺失需处理；SDK 与应用重试预算统一。
- ToolRegistry 注册唯一名称及版本，Pydantic 严格校验参数，复用 schema 转换；ToolExecutor 统一权限、Hook、执行和日志。AskUser 是中断交互而非任意工具副作用。
- V0.1 工具：list_files、glob、grep、read_file、write_file、edit_file、run_shell、ask_user，保留原设计只读 git_diff。edit_file 使用非空 old_text 唯一精确匹配与预期内容 hash；零匹配、多匹配、hash 冲突拒绝，原文件不变。write_file 明确创建/覆盖意图及预期版本；禁止默认覆盖用户改动。apply_patch、AST、LSP 延后。
- ORM 采用 SQLAlchemy 2.x 异步 engine/session + aiosqlite，repository/UoW 隐藏 ORM 对象；Alembic 独立迁移。数据库锁与外部 I/O 不跨事务持有。
