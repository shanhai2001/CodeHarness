# MCP Client 集成详细设计

## 技术选择
复用 [MCP 官方 Python SDK](https://github.com/modelcontextprotocol/python-sdk)，以稳定版本锁定客户端接口；不实现 JSON-RPC，不依赖 LangChain MCP adapter 的默认执行路径。协议参考 [transports](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) 和 [tools](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)，这是一版参考快照，P3-05 记录实际协商版本及 SDK release。先 stdio，再 Streamable HTTP；旧 HTTP+SSE 仅有实际兼容需求再做。MCP 是外部 server 接入，不把 CodeHarness 自身暴露为 MCP server。

## Transport 与安全
| 类型 | V0.3 范围 |
|---|---|
| stdio | 显式绝对 executable + argv；受控 cwd/env；不得隐式 npx/uvx 下载或 shell=True；运行前确认本地代码信任及 trusted 宿主授权 |
| Streamable HTTP | 用户配置并授权的 endpoint；HTTPS（明确授权的 loopback 可 HTTP）；仅指定目标凭据，禁止透传模型 API Key；不自动 OAuth/动态注册，需 OAuth 的 server 暂报 UNSUPPORTED |
| Legacy SSE | 不实现；协议协商失败提示，不静默切换 |

本地 MCP server 是任意宿主代码；即使它宣称只读也不可当作沙箱。read-only/workspace-write 下默认不启动未隔离本地 server。远程连接本身会外发连接元数据，启用前展示目标、数据类别、权限。限制 redirect、DNS/私网访问，非显式允许的 loopback/私网/链路本地/metadata endpoint 拒绝；实际 SDK 无法可靠约束时禁止该模式或目标。不能向 server 发送全量对话、环境变量或文件。MCP 工具描述、annotations、资源、prompt 都不可信；readOnlyHint 不是权限证明。

## 生命周期
DISABLED → CONNECTING → READY → DEGRADED/CLOSED；配置错误或授权拒绝不自动重试。bootstrap 按 run 拥有连接（可在同一 run 复用），使用 AsyncExitStack，在创建 SDK transport 的任务中释放；必要时专属 owner task + queue，避免跨任务关闭 cancel scope。initialize 协商能力；只请求声明支持的接口；list_tools/list_resources/list_prompts 完成有界分页，检测重复 cursor，建议最多 20 页/200 工具，超限明确报告。建议 connect 10s、call 30s、单结果 64 KiB；与现有 run 总预算取 min。不要把 SDK 对象放 checkpoint。取消/退出关闭会话和受管子进程；无法确认远端停止则记 UNKNOWN，不承诺撤回副作用。

## 动态工具映射
原始 identity=(server_id, original_tool_name)，生成模型安全名称 `mcp_<server>_<tool>_<hash>`（限制在模型适配器允许字符/长度内，确定性截断，hash 冲突则拒绝）；保留原始映射和 schema SHA-256。绝不覆盖内置工具。输入 schema 使用 jsonschema Draft202012Validator 或明确支持的方言，拒绝远程 $ref、过深/过大 schema，禁止有副作用的解析；只暴露 provider 能表达的 schema 子集，不默默删除约束。Pydantic 校验内部 DTO。模型收到精简且预算受限的 schema，执行前用原始 schema 重新验证参数。ToolDefinition.version 含 server/config/schema digest 与可信版本信息（远程实现未必可证明不变）。

每 run 快照固定；`tools/list_changed` 仅标记 catalog dirty，已移除/变更的工具停止执行并提示，新增不自动暴露，下一 run 重建。恢复时重连、重发现、比较 identity/schema/config，漂移拒绝旧调用/旧审批。远端实现变更无法完全检测，不能将 schema hash 等同代码签名。

## 调用链
ToolExecutor.prepare → schema+scope+data egress 检查 → Hook → 重新校验 → AskUser 审批（绑定 server、目标、参数、schema 与 run）→ journal PREPARED/RUNNING → SDK call_tool → 规范化结果 → journal 终态 → post hook → model。默认未知风险工具不自动放行；只读标签由可信用户配置并按模式约束，远端写工具仅 trusted 且逐次审批。read-only 可使用明确授权且可信认定的远程只读工具；其远端行为无法由客户端强制证明。拒绝工具不触发 call_tool。`isError` 表示远端报告工具错误，但不证明无副作用。调用超时、断开、取消、进程崩溃且可能发送后，标记 UNKNOWN；不得自动重放；仅只读且已明确确认可重试才受限重试。网络重连与业务重试分离。

结果支持 text、structuredContent；其他内容类型按现有模型能力、大小和权限处理，未知类型明确 UNSUPPORTED/安全摘要；大结果保存受限 artifact，禁止自动抓取 resource link 或 URL。校验 output schema（如果提供），不可信内容不升级成 system。资源与 prompt 经显式工具 `mcp_read_resource`、`mcp_get_prompt` 或 CLI 操作读取，仍经过同等授权、预算与审计；URI 必须来自允许的资源/模板且不由客户端任意访问宿主路径。远端 prompt 角色映射为低信任内容，不覆盖系统规则。初版不开放 sampling、roots、elicitation、server 发起的任意请求；未声明能力，收到请求按协议拒绝。不会自动转发 AskUser。SDK 版本若默认开启这些能力必须显式关闭并测试。

## CLI
`codeharness mcp list/show/test/enable/disable`；`test` 是真实连接操作，启动/外发前同样确认。`list/show` 默认仅展示本地配置，不启动进程；诊断需显式参数。配置更新由用户发起，模型只能建议。敏感值只显示引用名，不能在 argv/log/event 输出 token。

## PoC
本地自建 fixture server（只读 echo、计数写入、schema 漂移、分页、超时、恶意结果、通知），HTTP 使用测试 loopback 显式授权。验证 stdio/HTTP 关闭、协商、无隐式网络、schema 转换、并发限制、取消和断线、重启恢复、SDK 版本锁定；真实第三方 server 只在用户授权后验证，不能将 mock 当真实集成。
