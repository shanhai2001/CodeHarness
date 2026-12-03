# V0.3 Harness 扩展架构

状态：建议实施基线；继承 V1.9 和 V0.2，实际代码以 P3-01 核查为准。目标是让单 Agent 能发现、加载和使用可扩展能力，不改变五层架构、LangGraph StateGraph、SQLite、Mem0 + Milvus Lite。V0.3 不开发 HTTP API/Web、多 Agent、工作流、远程 workspace 或完整 OS 沙箱。

## 模块边界
| 模块 | 职责 | 不负责 |
|---|---|---|
| SkillManager / SkillProvider | 发现、校验、激活及按需读取 | 脚本自动执行、授予权限 |
| McpConnectionManager | 官方 SDK 会话、传输、能力协商、关闭 | 自研 JSON-RPC、授权绕过 |
| McpToolProvider | 将远程 schema 转成 ToolDefinition | 绕过 ToolExecutor |
| McpContextProvider | 经授权读取资源及 prompt | 自动注入任意服务器内容 |
| HookManager | 生命周期分发、顺序、决策合并 | 替代强制 Policy |
| ToolRegistry | 每 run 固定工具快照与名称映射 | 自动信任发现的工具 |
| AgentService | run 所有权、用户交互、事件序列 | MCP server 常驻托管 |
| bootstrap | 组合根、AsyncExitStack 生命周期 | 业务策略 |

```mermaid
flowchart TD
 A[CLI / AgentService] --> B[LangGraph Runtime]
 B --> C[Context Builder]
 C --> D[Skill Provider]
 C --> E[Memory Provider V0.2]
 C --> F[MCP Context Provider]
 B --> G[Tool Registry Snapshot]
 G --> H[Tool Executor]
 H --> I[Mandatory Policy + Hooks]
 I --> J[Workspace tools]
 I --> K[MCP Tool adapter]
 K --> L[MCP SDK Session]
 F --> H
 D --> H
```
图中的 D/F→H 指实际激活/读取请求走统一受控工具或同等授权服务，不是 Provider 每次 build 自动执行远程请求。Hook 横切模型、上下文、工具及 run 生命周期。

## 新增接口草案（非 SDK 已验证签名）
```python
class SkillCatalog(Protocol):
    async def discover(self, scope: Scope) -> list[SkillDescriptor]: ...
    async def activate(self, ref: SkillRef, ctx: ExecutionContext) -> SkillContent: ...
class McpConnectionManager(Protocol):
    async def open(self, server_id: str, ctx: ExecutionContext) -> ConnectionRef: ...
    async def close(self, ref: ConnectionRef) -> None: ...
class CapabilityRegistry(Protocol):
    async def snapshot(self, ctx: ExecutionContext) -> CapabilitySnapshot: ...
```
沿用现有 Tool、ToolProvider、ContextProvider、Hook 协议；上面的接口仅当真实需求无法用现有端口覆盖才新增。SDK 类型只留在 adapter，跨层使用 Pydantic/领域 DTO。禁止依赖 CLI 具体实现。CapabilitySnapshot 包含 run_id、config_revision、skill digest、MCP endpoint/config fingerprint、tool name/schema/version、hook revision、policy revision；只存安全元数据，不能存连接句柄或密钥。

## 目录建议
```text
src/codeharness/
  context/skills/{catalog,parser,manager,provider}.py
  context/mcp/{config,connections,provider,tool_provider,adapter}.py
  hooks/{base,manager,policy,registry,command}.py
  agent/tools/{registry,executor}.py    # 扩展现有实现
  agent/tools/builtin/skills.py
  interaction/cli/extensions.py
  infrastructure/{config,persistence,events}.py # 按实际布局修改
  bootstrap.py
 tests/{unit,contract,integration,e2e}/
```
仅在工作包需要时建文件；保持既有目录，若实际实现不同先记录映射。MCP SDK 可选 extra；未启用不连接、不启动任何子进程。无需 Docker。真实 OS 沙箱尚未选型，不能将 subprocess/cwd 当作安全隔离。

## Run 执行链
1. 读取可信配置及授权记录，创建 run 快照；只为启用且授权的 server 建立有界连接。
2. 发现 Skills 元数据与 MCP 工具 schema；编译模型可用列表，冲突或不兼容工具隔离。
3. ContextBuilder 合并系统规则、用户任务、Skill catalog、V0.2 memory 和近期历史；全部占用 Token 预算。
4. 模型调用前后触发 Hook；模型发出完整工具调用后进行统一校验、强制策略、Hook、审批和执行记录。
5. Skill 激活返回受限文档；MCP 执行走同一 journal；结果作为不可信数据回到模型。
6. 压缩保留已激活 Skill 的引用、必要指令及 revision；原始工具记录不删。运行结束/取消关闭本 run 拥有的连接；WAITING_USER 可释放连接，恢复时重新连接并核对快照。
7. 已撤销的权限即时生效；配置新增只在新 run 生效。恢复不能悄悄使用新版本扩展。未知外部副作用停止核对。
