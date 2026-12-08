# CodeHarness MCP 接入设计与开发计划（精简版）

- 状态：设计提案，替代原版 MCP 接入设计
- 建议路径：`docs/design/mcp_integration.md`
- 适用范围：Python 后端、Agent Runtime、Web UI，以及已有的 CLI（如适用）

> 本文以当前单用户 CodeHarness 为目标，优先打通 MCP 工具调用闭环。未读取项目最新源码；下文的模块名、字段名及接口均为建议，开发前须检查现有实现，优先复用，不为匹配本文重构已有模块。

## 1. 设计目标与功能范围

CodeHarness 作为 MCP Host，通过官方 MCP Python SDK 连接外部 MCP Server，自动发现其工具，将其注册到现有工具体系中，使 Agent 能像调用内置工具一样调用 MCP 工具。

### 1.1 首版范围（P0）

- 支持 STDIO 本地子进程、Streamable HTTP 和新版客户端兼容的旧版 HTTP+SSE 远程连接。
- 支持全局配置、表单添加、常见 `mcpServers` JSON 导入、静态 Header 与环境变量认证。
- 支持工具发现、分页、注册、调用及结果适配。
- 支持 Server 和单个 Tool 启停、手动刷新、手动重连。
- 支持设置页面及 `/mcp` 管理入口；复用已有工具权限审批机制。
- 保证连接与调用超时、故障隔离、凭证保护、资源释放。

### 1.2 当前不开发

| 类别 | 功能 |
| --- | --- |
| 有实际需求后再评估（P1） | OAuth、工作空间级配置、工具变更通知、自动重连 |
| 不纳入当前设计 | MCP Registry/市场、工具检索与按需加载、Resources、Prompts、Sampling、Elicitation、MCP Apps、连接池、多租户平台、MCP Gateway、独立监控平台 |

不为上述功能预建接口、占位模块、数据库表或任务调度器。若 SDK 自带某些能力，也不代表 CodeHarness 首版必须向用户开放。仅支持静态认证的首版不能连接 OAuth-only Server，应给出明确提示。旧版 HTTP+SSE 属于兼容能力而非主推传输，用于高德等服务仍只暴露 `/sse` 端点的场景；新接入优先使用 Streamable HTTP。

部署仍只需启动 CodeHarness；STDIO Server 由其启动为子进程，HTTP Server 由提供者自行运行。外部 Server 所需的 Node.js、Python 等运行环境由用户准备，不新增 CodeHarness 必须部署的服务或 Docker 容器。

## 2. 技术选型与总体架构

采用 [MCP 官方 Python SDK](https://github.com/modelcontextprotocol/python-sdk)，由 SDK 处理协议协商、传输、序列化及客户端通信。先检查项目 Python 版本、现有依赖及 lockfile，选择兼容的稳定 SDK 版本（已有兼容版本则优先复用），不强制升级至某个大版本。不混用不同 SDK 版本的接口。

如项目使用 uv 且尚未依赖 SDK，可执行 `uv add mcp`，随后核对解析结果并锁定版本。实际调用签名以所选版本的官方文档和本地测试为准。

```mermaid
flowchart TD
    UI[设置页面 / mcp] --> CFG[现有配置管理]
    CFG --> M[MCPManager]
    M --> SDK[官方 MCP Python SDK]
    SDK --> S1[本地 STDIO Server]
    SDK --> S2[远程 HTTP / SSE Server]
    M --> AD[工具定义与结果适配]
    AD --> REG[现有 Tool Registry]
    A[Agent Runtime] --> REG
    A --> E[现有 Tool Executor]
    E --> P[现有权限审批]
    P --> B[内置工具]
    P --> M
```

建议仅新增以下代码（路径以现有项目结构为准）：

```text
mcp/
├── __init__.py
├── manager.py   # SDK 会话、连接、发现、调用、关闭
├── adapter.py   # 工具定义与结果转换
└── config.py    # 可选：配置模型和校验
```

若已有配置模块能容纳 MCP 字段，不单独创建 `config.py`。适配器使用普通函数即可，不强制设计抽象基类。MCPManager 直接使用 SDK，不额外包装完整 MCPClient。复用现有 Tool Registry、Tool Executor、权限、日志、配置和错误处理；如已有 tracing，沿用工具执行链路，不引入新监控。

## 3. MCP 配置设计

### 3.1 配置存储

首版只有全局配置，使用现有设置存储及凭证机制。不新增数据库，不引入项目级覆盖、合并或迁移框架。支持导入和导出常见 `mcpServers` JSON（导出时不得包含真实秘密）。

```json
{
  "mcpServers": {
    "context7": {
      "type": "http",
      "url": "https://mcp.context7.com/mcp",
      "enabled": true
    },
    "local_docs": {
      "type": "stdio",
      "command": "python",
      "args": ["/absolute/path/to/server.py"],
      "env": {"SERVICE_TOKEN": "${SERVICE_TOKEN}"},
      "enabled": false,
      "disabledTools": ["delete_document"]
    },
    "amap": {
      "type": "sse",
      "url": "https://mcp.amap.com/sse?key=${AMAP_API_KEY}",
      "enabled": false
    }
  }
}
```

上述地址、路径和工具名仅用于示意配置格式，未在项目环境中测试，不应被自动安装或启动。

| 字段 | 说明 |
| --- | --- |
| 对象键 | Server 唯一名称，非空；重名需确认覆盖 |
| `type` | `stdio`、`http`（Streamable HTTP）或 `sse`（旧版 HTTP+SSE） |
| `command` / `args` | STDIO 必填启动命令 / 参数数组（可空） |
| `env` | 可选环境变量，支持凭证引用 |
| `cwd` | 可选 STDIO 工作目录 |
| `url` | HTTP/SSE 必填地址；支持在 URL 中嵌入 `${ENV_VAR}` 引用 |
| `headers` | 可选 HTTP 请求头，支持凭证引用 |
| `enabled` | 是否启用；新增或导入未明确启用时默认为 false |
| `disabledTools` | 禁用的原始工具名列表，默认空 |

不同时设计 allowlist 和 denylist，不开放连接/工具超时的用户配置项。程序内部可先采用连接及发现总超时 30 秒、单次工具调用 60 秒、关闭等待 5 秒作为可调整初始值；若项目已有统一超时约定则优先复用。交互式长任务的超时适配后续根据实测决定。

### 3.2 导入、保存与信任

1. 解析 JSON；支持标准 `mcpServers` 对象，缺少 `type` 时仅在 `command` 或 `url` 唯一明确时推断。字段冲突、未知传输类型、缺少必填项或无法解析的凭证引用，应明确报错，不静默丢弃关键字段。
2. 显示待添加的 Server；同名项须用户确认覆盖，取消时保持原配置不变。
3. 保存配置；用户明确确认信任并启用后连接。即使导入内容写着 `enabled: true`，也不得绕过信任确认。连接测试同样不得绕过确认。
4. 连接失败时保留配置、展示脱敏错误并允许重连；失败 Server 不注册可用工具。

`enabled` 是用户期望的启用状态，不是连接成功或信任的证明。信任记录由应用控制，不能从导入 JSON 继承；启动命令、参数、工作目录、地址或认证等重要配置改变时，重新确认信任。复用现有审批/设置能力保存该记录，不另建信任平台。

`${VAR}` 表示环境变量或已有凭证系统支持的引用；可用于 `env`、`headers` 和 `url`，仅在连接或启动时解析，不写入普通日志、返回给前端或注入模型。URL 中 `key`、`token`、`secret`、`password` 等查询参数如果填写字面值，API 和导出只显示 `***`，编辑未替换时按原值合并。无现成秘密存储时优先支持环境变量引用，不自建密钥管理系统，也不声称普通 JSON 明文存储是安全凭证库。

## 4. MCPManager 实现

### 4.1 最小职责

- 读取已启用且受信任的配置，建立 SDK 连接并发现工具。
- 保存连接句柄、连接状态、工具快照和脱敏错误。
- 根据内部工具映射发起调用；支持刷新、重连、关闭。
- 在禁用、删除或连接失效时注销相关工具。

可使用以下逻辑接口表达职责，非强制类签名：

```python
async def connect(server_name, runtime_context): ...
async def disconnect(server_name, runtime_context): ...
async def refresh_tools(server_name, runtime_context): ...
async def call_tool(server_name, original_tool_name, arguments, runtime_context): ...
async def close_all(): ...
```

SDK 使用顺序（伪代码，非 SDK 真实 API）：

```text
进入 SDK 管理的 STDIO / Streamable HTTP / HTTP+SSE 客户端上下文
    建立连接并完成 SDK 所需的协议初始化
    分页发现工具，校验并发布工具快照
    在连接有效期间处理工具调用和刷新请求
退出客户端上下文，释放连接和子进程
```

连接与关闭必须遵循 SDK 的异步上下文管理约束；若 SDK 使用 AnyIO cancel scope，则由同一生命周期任务进入和退出，不在不同请求任务中随意关闭上下文。先验证本地最小 Server 与 HTTP 测试 Server，再接入 Agent。

### 4.2 生命周期

状态仅保留 `disconnected`（未连接）、`connecting`（连接中）、`connected`（已连接）、`error`（连接失败）、`disabled`（已禁用）。`enabled` 与信任状态独立；已配置但未信任的 Server 不启动，界面提示待确认。

| 操作 | 行为 |
| --- | --- |
| 初始化 Runtime | 连接已启用且受信任的 Server；连接失败不阻止内置工具使用 |
| 启用 | 确认信任后连接，发现完成再发布工具 |
| 禁用或删除 | 停止新调用，撤销工具，有界等待或取消执行中的请求，再关闭连接 |
| 修改 | 按顺序关闭旧连接、保存新配置、重新确认信任并按需连接 |
| 刷新 | 在有效连接上重新发现工具，完整成功后替换该 Server 的工具列表 |
| 重连 | 关闭旧连接后重新连接、发现工具 |
| 程序退出 | 关闭所有连接并清理受管理子进程 |

使用现有 Runtime 生命周期管理连接，不在每次 Tool Call 时重新启动 Server。对同一个 Server 实例的启停、修改、刷新和调用进行必要的串行化，首版用异步锁或同一所有者任务协调即可；管理操作和调用均有界，不等待用户审批时持有连接管理锁。不增加 generation 机制、连接池或自动重连调度器。

全局配置不等于跨工作空间共享连接。优先将连接和工具快照绑定到已有工作空间 Runtime；如果项目存在多个独立 Runtime，不跨工作空间共享有状态连接、工具快照或工作目录。全局启停/修改需更新受影响的活动 Runtime，执行前仍读取最新配置。未提供 `cwd` 时使用明确的工作空间根目录（无工作空间时使用明确的应用工作目录），不依赖 Web 请求的临时 cwd。无需实现复杂的连接复用策略。

## 5. 工具注册与执行

### 5.1 工具发现和注册

1. 通过 SDK 获取 `tools/list` 结果；存在分页游标则继续，直到完整获取。对重复游标、异常大列表或过大 Schema 设置合理上限并报错。
2. 校验工具名和输入 Schema；保留原始工具名称与 Server 标识，转换为现有内部 Tool 定义。
3. 过滤 `disabledTools`，将已连接、启用、受信任的工具发布到当前 Runtime 的 Tool Registry。刷新时只替换对应 Server 的完整快照；失败不发布半份列表，连接失效则撤销工具。
4. 模型请求复用已有供应商适配器，把可用 MCP 工具与内置工具一并传入；首版不设计工具检索或按需加载。

工具命名规则：`mcp__<server_name>__<tool_name>`，例如 `mcp__local_docs__search_docs`。遵循模型供应商的字符及长度限制，必要时规范化并使用确定性短哈希解决冲突。保存显式映射，不靠拆分名称猜测原始工具名。内部元数据不可由模型填写或覆盖。

### 5.2 调用流程

```mermaid
sequenceDiagram
    participant A as Agent Runtime
    participant E as Tool Executor
    participant P as 现有权限机制
    participant M as MCPManager
    participant S as MCP Server
    A->>E: 模型生成的 Tool Call
    E->>E: 查找工具并校验参数
    E->>P: 检查权限
    alt 允许或审批通过
        E->>M: 内部工具映射与参数
        M->>M: 再检查启用、信任和连接状态
        M->>S: SDK tools/call
        S-->>M: MCP Result
        M-->>E: 适配后的 Tool Result
    else 拒绝
        E->>E: 生成拒绝结果，不调用 Server
    end
    E-->>A: 统一 Tool Result
```

必须在实际调用前再次检查最新启停状态、权限及 Runtime 归属，避免旧模型上下文或审批期间的配置变更导致绕过禁用。若工具目标、参数或重要配置在审批后发生变化，应重新校验并按需重新审批。

### 5.3 结果适配

| MCP 返回类型 | 处理方式 |
| --- | --- |
| 文本 | 转换为现有文本工具结果 |
| 结构化 JSON | 保留结构；若现有接口只支持文本，安全序列化 |
| 图片等多媒体 | 复用已有多模态结果能力；不支持则明确说明，不把大段 base64 直接塞进上下文 |
| 资源引用 | 保留可表示的引用信息，不自动执行额外资源读取 |
| `isError` 或协议异常 | 转换为现有工具失败结果 |

复用已有工具输出长度限制、截断和上下文管理能力，确保不会因超大结果耗尽上下文。MCP 返回内容是外部不可信数据，不得提升为系统指令。

## 6. 前端交互与接口

在已有设置侧边栏新增 `MCP Servers`，沿用模型供应商、Skills 等设置模块的视觉和交互组件。不开发独立的 MCP 控制台。

| 页面 | 必要功能 |
| --- | --- |
| MCP 列表页 | Server 名称、类型、连接状态、工具数量、启停开关、添加入口；点击进入详情 |
| 添加页/弹窗 | 表单添加、JSON 导入、信任确认、保存并启用；连接失败可查看错误 |
| Server 详情页 | 编辑、删除、重连、刷新、工具名称和描述、单个工具启停 |

添加表单：名称；连接方式（STDIO / Streamable HTTP / SSE）；STDIO 显示命令和参数数组，HTTP 与 SSE 显示 URL；高级选项显示 env、cwd 或 headers。不要求用户输入工具名称、描述及 Schema，连接成功自动发现。导入配置自动填充，不要求重复填写。秘密字段脱敏，不把存储的明文凭证回显到页面。

`/mcp` 由已有斜杠命令系统直接处理，不发送给 LLM。Web 端打开 MCP 管理页或已有设置面板；若存在 CLI，可展示简洁列表或利用已有管理交互，不额外实现七套子命令。

后端优先复用现有设置 API；若缺少对应接口，可参考以下最小语义，不强制路由名称：

| 建议接口 | 行为 |
| --- | --- |
| `GET /api/mcp/servers` | 查询全局配置的脱敏摘要、当前 Runtime 状态及工具列表 |
| `POST /api/mcp/servers` | 新增单个或导入多个 Server；确认覆盖及信任后可启用 |
| `PATCH /api/mcp/servers/{name}` | 编辑配置、Server 启停、更新 `disabledTools` |
| `DELETE /api/mcp/servers/{name}` | 禁用、清理连接及配置 |
| `POST /api/mcp/servers/{name}/actions` | `reconnect` 或 `refresh` |

操作涉及运行时连接时明确当前工作空间；全局修改必须由后端传播到活动 Runtime。后端验证信任审批结果，不仅依赖前端传入布尔值。连接动作可复用现有异步请求机制；不新增独立状态事件总线、WebSocket 或轮询服务。单个工具启停通过更新禁用列表实现，无需专门的 CRUD API。

## 7. 安全与异常处理

首版按受信任的单用户部署设计，不实现多租户平台，但不能省略安全边界。

- **两层授权：** 第一次启动/连接外部 Server 以及重要配置变更时确认信任；每次工具调用复用现有 allow/ask/deny 权限。未知 MCP 工具默认 ask；不得仅根据 Server 的 `readOnlyHint` 自动放行。
- **STDIO 安全：** 不通过 shell 拼接执行命令；按命令与参数数组启动。只传必要环境变量，避免泄漏应用密钥。外部程序拥有其运行账号权限，工具审批不能限制程序启动后的所有行为；不要将其描述为沙箱。
- **HTTP 安全：** 仅允许 HTTP(S)；远程凭证使用 HTTPS。复用现有网络访问策略，防止未授权访问内部网络、云元数据等敏感地址；本机 HTTP MCP 需明确允许。处理重定向时不能绕过地址校验或向无关域名转发凭证。
- **凭证与输出：** 不记录 Header、Token、完整秘密环境变量；错误信息脱敏。外部内容不得修改权限策略或系统提示词。
- **故障隔离：** 一个 Server 连接/调用失败只影响该 Server 或本次工具调用，不让整个 Agent 崩溃；资源关闭失败复用现有日志记录。
- **超时与取消：** 使用 SDK/现有超时和取消机制；写入、删除等工具超时可能已产生副作用，不自动重放。禁用只能阻止后续调用，不保证已执行操作回滚。

错误直接复用已有错误类型和 Tool Result；只需要区分配置错误、未信任/权限拒绝、认证失败、连接失败、超时/取消、工具不可用、参数或 Server 执行错误等实际场景，不为每个协议错误建立新的异常类。OAuth-only Server 明确提示暂不支持；旧版 SSE Server 已支持，但不能假装连接成功或隐藏认证失败。

## 8. 开发计划与验收标准

### 阶段一：打通 MCP 调用

- [ ] 检查现有配置存储、Runtime 生命周期、工具接口、权限和前端设置模块，确定接入点及 SDK 版本。
- [ ] 增加最小 MCP 配置模型、解析和信任确认，支持 STDIO / HTTP / SSE 及静态认证。
- [ ] 实现 MCPManager，完成连接、初始化、分页发现、直接调用及关闭。
- [ ] 测试本地与 HTTP 测试 Server、错误凭证、超时和子进程清理。

验收：不依赖 LLM，能通过后端测试发现并成功调用三种传输的工具，错误能被隔离并释放资源。

### 阶段二：接入 Agent Runtime

- [ ] 实现轻量工具适配器、唯一工具名映射、注册与注销。
- [ ] 复用 Tool Executor、权限校验、结果转换和上下文限制。
- [ ] 实现 Server/Tool 启停、刷新及重连，确保执行时检查最新状态。
- [ ] 验证不同 Runtime 的工作目录和会话不会串扰。

验收：Agent 能通过 Function Calling 实际执行 MCP 工具并利用结果继续推理；拒绝、禁用、连接失败等情况不发起未授权调用，内置工具保持可用。

### 阶段三：完成管理界面

- [ ] 在设置中实现 MCP 列表、添加表单/JSON 导入、详情页。
- [ ] 实现覆盖确认、信任确认、状态展示、编辑删除及工具启停。
- [ ] 实现 `/mcp` 入口，复用已有交互和后端接口。
- [ ] 完成端到端回归测试。

验收：用户无需手动填写工具 Schema 即可添加 Server、发现工具、在对话中执行、禁用并释放连接；重启后保留配置和审批状态，未信任配置不得自动启动。

### 最小回归用例

| 场景 | 预期结果 |
| --- | --- |
| STDIO、HTTP、SSE 正常连接；多页工具列表 | 正确发现并调用所有允许的工具 |
| 两个 Server 同名工具；规范化后重名 | 唯一映射，调用路由正确 |
| 导入重名、非法配置、未知传输 | 明确确认或报错，不误启动 |
| 未信任配置、权限拒绝、工具或 Server 已禁用 | 不启动未授权程序，不调用被禁用或拒绝的工具 |
| 审批期间禁用或修改配置 | 实际调用前复查，阻止旧调用或重新审批 |
| 重复启停、修改、刷新、并发调用 | 无重复工具、陈旧注册或连接泄漏 |
| Server 断开、超时、返回 `isError` | 正确失败，不影响其他工具，不自动重放副作用操作 |
| 静态认证、错误凭证、超大/多媒体结果 | 凭证不泄漏，结果安全适配或明确报错 |
| 多工作空间（如项目支持） | 工作目录、连接状态与工具快照不串扰 |
| 应用关闭及重启 | 连接和受管理子进程释放，配置正确恢复 |
| `/mcp` 与前端管理流程 | 不调用 LLM；添加、启停、刷新、重连及删除行为一致 |

交付约束：以上 P0 验收通过即完成本模块，不以 P1 功能作为交付条件。任何新增抽象层、服务、表或扩展功能，均需有现有代码或实际需求支持；不得仅为了符合示例命名而重构项目。

参考：[MCP 官方 Python SDK](https://github.com/modelcontextprotocol/python-sdk) · [MCP 官方规范](https://modelcontextprotocol.io/specification/) · [Claude Code MCP](https://code.claude.com/docs/en/mcp) · [OpenCode MCP](https://opencode.ai/docs/mcp-servers/)
