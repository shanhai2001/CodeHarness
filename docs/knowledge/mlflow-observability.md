# MLflow 本地可观测性接入

## 背景

CodeHarness 需要观察 Agent、模型、工具、上下文和记忆执行，但不引入 Docker、外部数据库或第二套监控存储。实现选择 MLflow 3.18.0，复用 Python Tracing SDK、SQLite 和公共查询接口，并通过 CodeHarness 现有启动/关闭流程管理生命周期。正式界面是 CodeHarness 的中文监控页，原生 MLflow 只保留为高级诊断入口。

## 关键约束

- 监控默认关闭；`embedded` 是默认模式，但只有配置 `enabled=true` 后才挂载和初始化。
- 不采集 Prompt、源码、工具参数、工具结果、异常消息、环境变量或凭证。
- 只写固定名称、固定类型的白名单属性；未知字段直接丢弃。
- SDK 初始化、Span 创建和属性写入均 fail-open，监控失败不得改变业务结果或触发业务重试。
- MLflow 只用于诊断，不参与恢复、权限、审批或 Agent 决策。

## 中文查询层与 UI

### 边界

- MLflow 负责 Trace/Span 写入、SQLite schema 和 `MlflowClient` 查询；CodeHarness 负责业务 ID、中文 DTO、聚合、筛选、缓存和页面。
- 不直接读取 MLflow SQLite 表，不解析其私有 HTTP API，不 Fork 或逐字翻译原生前端。
- 列表使用 `include_spans=False`，只加载根 Trace 摘要；详情按 Trace ID 读取 Span。
- `page_token` 包装为 base64 不透明游标，不解析或展示 MLflow 内部结构。
- 会话筛选使用 `metadata.mlflow.trace.session`，旧 Trace 可能只有 metadata、没有新 session tag；MLflow 3.18 不支持 `OR` 表达式，不能把 tag 与 metadata 直接拼接。
- 概览最多扫描 2,000 条 Trace，缓存 30 秒；详情最多返回 500 个 Span。
- `/api/observability/*` 只接受 loopback 客户端，并返回 `Cache-Control: no-store`。

### 摘要 tags

根 Trace 完成时补写低基数 tags，避免列表为显示工具数逐条读取 Span：

- `codeharness.session_id`
- `codeharness.agent.attempt`
- `codeharness.outcome`
- `codeharness.model.id`
- `codeharness.tool.count`
- `codeharness.tool.error_count`
- `codeharness.llm.call_count`
- `codeharness.tool.failed_names`，最多前 3 个

旧 Trace 缺少新 tags 时 UI 显示 `—`，不按 0 处理，也不为列表触发 N+1 Span 扫描。工具执行抛异常时也要计入失败数；只在“工具返回了 ToolResult”后统计会漏掉异常路径。

### 前端陷阱

- 监控入口必须独立于 `status=ready` 显隐；状态查询失败或监控关闭时仍应能从左侧 Activity 打开说明页。
- 24 小时范围不能只显示 `HH:mm`，否则起止两端可能同为当前小时。趋势轴至少显示月/日与时分。
- 深色主题使用固定 Tailwind 颜色时，深色覆盖必须包含新的选中态和图表颜色；只映射背景而遗漏文字，会造成移动端胶囊文字不可见。
- 从详情返回列表时，列表可能重新请求或重挂载。焦点恢复应等待目标行实际出现（如 `MutationObserver`），不能依赖单次固定延时。
- 原生 MLflow 仅通过新窗口打开，并带 `noopener`/`noreferrer`；不再用 iframe 作为默认监控页。

## 同端口 embedded

### 已解决现象

将 MLflow FastAPI 应用挂到 CodeHarness 的 `/observability/` 后，需要同时保证：

1. MLflow 页面、健康检查和静态文件可访问；
2. `/api`、SSE 和健康检查仍由 CodeHarness 先匹配；
3. 远程客户端不能直接读取本机监控数据；
4. MLflow 加载失败时 Agent 仍能启动。

### 实现

- 使用固定版本 `mlflow[genai]==3.18.0` 的 `mlflow.server.fastapi_app.create_fastapi_app()`。
- 在导入 MLflow server 前设置 `_MLFLOW_STATIC_PREFIX=/observability`、SQLite store、artifact destination 和关闭遥测环境变量。
- 在应用 lifespan 中追加 `/` 兜底挂载；Starlette 先匹配已注册的 API 路由，再由兜底路由处理 `/observability`。
- 兜底路由只转发 `/observability` 路径；其他未匹配路径返回 404，WebSocket 直接关闭。
- 监控 HTTP 请求只接受 loopback 客户端。SSH 端口转发在服务器侧仍表现为 loopback；直接远程访问返回 403。
- 挂载或 SDK 初始化失败时返回 degraded，不自动切换到其他监听服务。
- CodeHarness 前端在 embedded 模式通过同源 iframe 全屏展示 `/observability/`，保留当前会话状态；MLflow 返回 `X-Frame-Options: SAMEORIGIN`，因此不能直接跨端口嵌入 managed UI。

### 版本耦合

`create_fastapi_app` 和 `_MLFLOW_*` 环境变量不是 MLflow 对外承诺的长期稳定 API。升级 MLflow 前必须重新验证：

- 页面、静态 JS/CSS 和 `/health`；
- SQLite migration 和 Trace 查询；
- 原有 `/api`、SSE 路由顺序；
- 关闭后无后台日志队列或进程残留。

## managed 子进程

- 只绑定配置校验后的 loopback host；默认端口 5000，冲突时直接 degraded，不连接未知服务。
- 使用 `RunLock` 保证单一 CodeHarness 实例拥有 MLflow server。
- 健康检查使用无代理 `urllib` opener；子进程设置 `start_new_session=True`。
- 关闭先 flush SDK，再向整个进程组发送 SIGTERM，超时后发送 SIGKILL。
- 启动失败和进程意外退出都保持 Agent 可用；进程退出后释放所有权锁，但暂不自动重启。
- stdout/stderr 由后台线程持续消费，日志限制为约 1 MB 并保留一份轮转备份，避免 PIPE 堵塞或日志无限增长。

## 本地 HTTP 代理陷阱

### 现象

MLflow server 已显示 `Uvicorn running on http://127.0.0.1:<port>`，但健康检查一直失败，服务端每秒打印 `Invalid HTTP request received`。

### 根因

开发环境设置了 `HTTP_PROXY` 和 `HTTPS_PROXY`，但没有为 loopback 配置 `NO_PROXY`。健康检查请求被发送到代理，代理不能正确转发或改变了请求格式。

### 方案

- 健康检查使用 `ProxyHandler({})`，明确不走代理。
- MLflow SDK 初始化前为 `NO_PROXY` 和 `no_proxy` 合并 `127.0.0.1`、`localhost`、`::1`。
- managed 子进程继承修正后的环境变量。

## 属性白名单

`annotate()` 不按 `codeharness.*` 前缀放行，而是使用明确的数字、布尔和字符串字段集合。标准容器也做结构校验：

- `mlflow.chat.tokenUsage` 只能包含 `input_tokens`、`output_tokens`、`total_tokens`，且必须是非负整数；
- `mlflow.llm.cost` 只能包含 `input_cost`、`output_cost`、`total_cost`，且必须是非负有限数值；
- 字符串字段最长保留 256 个字符；
- 未知字段、任意 dict/list、负数、NaN 和无穷值全部丢弃。

异常路径只写稳定错误码和 MLflow ERROR 状态，`__exit__` 不接收业务异常，避免 SDK 自动记录异常消息或堆栈。取消单独写 `codeharness.outcome=cancelled` 和 `CANCELLED` 错误码。

## 当前埋点

- `agent.run`：首次执行和恢复执行各自根 Trace；
- `llm.call`：provider、model、streaming、attempt、TTFT、finish reason 和 Token usage；
- `tool.<registry_name>`：工具名、调用 ID、结果状态和输出字节数；
- `context.build` / `context.compact`：Token、预算、压缩策略和结果；
- `memory.retrieve` / `memory.write`：检索数量、注入大小和写入结果；
- `embedding.generate`：Embedding 维度探测的模型、批大小和实际维度。

尚未覆盖跨持久化中断的 `approval.wait`、SubAgent 和 Mem0 内部 Embedding 请求。审批状态仍以 CodeHarness Runtime 为准，不能用已落库 Trace 替代。

## 验证要点

- 未初始化 SDK 时 `traced_span` 返回空上下文；
- 业务异常和取消原样传播，Span 只记录稳定错误码；
- 敏感或未知属性不进入 Span；
- embedded 下原有 API 和 SSE 正常，MLflow 页面和健康检查正常，非 loopback 返回 403；
- managed 使用临时目录和临时端口启动，能写入 Trace，停止后进程组不存在；
- 默认配置不启动 MLflow，不产生数据目录外副作用。
