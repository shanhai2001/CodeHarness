# CodeHarness Agent 可观测性中文 UI 设计

- 状态：已实现（10k 性能基准待补）
- 日期：2026-12-07
- 分支：`feat/mlflow-observability`
- 适用范围：CodeHarness 本地 Web、Agent Runtime、MLflow Tracing 适配层

## 1. 背景与结论

当前已经完成 MLflow 3.18.0 接入。MLflow 提供 Python Tracing SDK、SQLite 存储、Trace/Span 数据结构、Token 用量、成本字段和原生查询接口。现有 CodeHarness 前端通过同源 iframe 全屏展示 MLflow 原生 UI。

这个方案证明了数据链路可用，但作为正式产品界面存在明显问题：

- 界面以英文为主，术语和 CodeHarness 用户的任务模型不一致。
- 原生 UI 面向通用 MLflow 实验管理，入口、筛选和详情信息过多。
- iframe 只是容器，无法复用 CodeHarness 的会话、运行、工作空间和权限语义。
- MLflow 是 Apache-2.0 的 Python 项目，可合法使用和集成，但它的前端与版本强耦合，不适合直接改造成 CodeHarness 产品页。

本设计建议：

> **保留 MLflow 作为采集、存储和查询内核，自研 CodeHarness 的中文查询层与监控 UI。原生 MLflow UI 降级为高级诊断入口，不再作为默认监控界面。**

这不是重写 MLflow，也不是 Fork 它的前端。我们只做一层稳定 DTO/API，加上三个中文页面：

1. 监控概览
2. 执行记录
3. 执行链路详情

整体属于中等规模改造。按单人开发估算，MVP 约需 **9–14 个工作日**；如果包含保留期清理、完整浏览器验收和性能加固，按 **2–3 周** 排期更稳妥。

## 2. 设计目标与非目标

### 2.1 目标

1. 用户不需要理解 MLflow 的 Experiment、Run、Trace 原生概念，也能完成日常诊断。
2. 默认界面全部使用中文，保留必要的模型名、工具名和 Trace ID。
3. 能够看到最近执行的成功率、失败率、耗时、Token 和工具调用情况。
4. 能够按时间、状态、会话、运行、工作空间和模型筛选执行记录。
5. 能够查看一次执行中的 Span 树和耗时瀑布，并快速定位失败步骤。
6. 监控查询失败时只影响监控页，不影响 Agent 对话和任务恢复。
7. 默认在本机完整采集模型请求、模型响应、工具参数和工具结果，不脱敏、不截断。
8. 只依赖 MLflow 公共 Python API，不直接读写它内部的 SQLite 表。

### 2.2 非目标

- 不 Fork MLflow 前端，不做整套英文界面的逐字翻译。
- 不自研 Trace 协议、Exporter、Span 数据库或分布式链路系统。
- 不重写 MLflow 的 SQLite schema 和迁移机制。
- 不在首期实现模型自动评测、复杂告警、团队协作、多租户权限和公网部署。
- 不为启用完整采集前产生的旧 Trace 回填缺失内容。
- 不实现自动清理、多用户按角色授权的清理流程或远程共享。
- 不把 Agent 的真实运行状态从 CodeHarness 数据库迁移到 MLflow。
- 不用 MLflow 数据替代恢复、权限、审批或取消判定。

## 3. 复用与自研边界

### 3.1 总体原则

```text
写链路：CodeHarness 埋点 -> MLflow SDK -> MLflow SQLite
读链路：CodeHarness 中文 UI -> CodeHarness 查询 API -> MlflowClient -> MLflow SQLite
备用链路：高级诊断 -> 原生 MLflow UI
```

MLflow 负责“记录发生了什么”，CodeHarness 负责“用产品语言解释它”。

### 3.2 边界矩阵

| 能力 | 决策 | 说明 |
|---|---|---|
| Trace/Span 创建、异步上下文传播 | 复用 MLflow SDK | 保留现有统一埋点边界 |
| Span 父子关系、时间、状态 | 复用 MLflow | 不自建链路协议 |
| SQLite 存储、schema migration | 复用 MLflow | 不直接操作内部表 |
| Token 用量、成本标准字段 | 复用 MLflow 字段 | 成本未知时显示“未知”，不显示为免费 |
| Trace 查询和详情读取 | 复用 `MlflowClient` 公共接口 | 不依赖私有 HTTP 路由 |
| Trace 删除 | 复用 `MlflowClient.delete_traces` | 仅提供 UI 手动入口和二次确认 |
| 原生 Overview/Trace Viewer | 仅保留为高级诊断 | 不作为正式产品页面 |
| 中文业务 UI | 自研 | 概览、列表、详情、空状态和错误状态 |
| 查询转换与稳定 DTO | 自研 | 隔离 MLflow 类型和版本变化 |
| 会话、运行、工作空间关联 | 自研映射 | 通过低基数 Trace tags 关联 |
| 概览统计、P50/P95、成功率 | 自研 | 基于 MLflow 查询结果计算，不直接 SQL 聚合 |
| 保留期清理 | 自研手动触发 | 调用 MLflow 公共删除接口，不自动执行 |
| 完整内容采集 | 自研 Span inputs/outputs 写入 | 默认开启，不脱敏、不截断，仅保存在本机 |
| 查询元数据白名单 | 自研 | tags/attributes 仍只是低基数诊断字段，完整内容不进入 tags |
| 监控摘要缓存 | 自研 | 降低成本并限制 SQLite 查询频率 |

### 3.3 明确不做的事

- 不把 MLflow 的 React 前端复制进 CodeHarness 仓库。
- 不通过翻译文件覆盖 MLflow 原生前端。
- 不解析或修改 MLflow 内部 SQLite 表。
- 不使用 MLflow 私有 Web API 作为稳定接口。
- 不为每次 Agent 执行创建传统 MLflow Run。
- 不在列表接口中逐条调用 `get_trace()` 获取详情。

## 4. 总体架构

```mermaid
flowchart LR
    A[Agent Runtime] --> B[CodeHarness 埋点门面]
    B --> C[MLflow Python SDK]
    C --> D[(MLflow SQLite)]

    U[CodeHarness 中文监控 UI] --> Q[CodeHarness 查询 API]
    Q --> S[ObservabilityQueryService]
    S --> M[MlflowClient 公共接口]
    M --> D

    U -.高级诊断.-> N[原生 MLflow UI]
    N --> D
```

### 4.1 分层职责

| 层 | 职责 | 约束 |
|---|---|---|
| Interaction / Web UI | 中文页面、筛选、图表、Span 树 | 只消费 CodeHarness DTO |
| API 适配 | 参数校验、loopback 限制、HTTP 错误 | 不返回 MLflow 原始对象 |
| Observability Query | 查询、转换、聚合、缓存、降级 | 可调用 MLflow，不参与 Agent 决策 |
| MLflow Adapter | SDK 初始化、写入、删除、查询 | 公共 API，失败不影响业务 |
| MLflow Storage | Trace/Span 持久化 | 不直接操作内部表 |

`ObservabilityQueryService` 属于诊断基础设施，不被 Agent、Context、Workspace 层反向依赖。查询 API 是只读旁路，不能出现在对话主流程的同步调用链中。

### 4.2 建议模块

```text
src/codeharness/observability/
├── mlflow_adapter.py       # 保留：写入和 SDK 生命周期
├── lifecycle.py            # 保留：embedded/managed/off
├── dto.py                  # 新增：面向前端的稳定数据结构
└── query_service.py        # 新增：MLflow 查询、映射、聚合和缓存

src/codeharness/api/observability.py
                            # 扩展：status/summary/traces/detail

web/src/features/observability/
├── ObservabilityPage.tsx          # 新增：完整中文监控页
├── ObservabilityOverview.tsx      # 新增：概览、趋势和状态分布
├── ObservabilityTraceList.tsx     # 新增：执行记录、筛选和游标分页
├── ObservabilityTraceDetail.tsx   # 新增：详情、Span 树和瀑布
├── TraceStatusBadge.tsx           # 新增：中文状态标识
└── format.ts                      # 新增：中文格式化和白名单字段标签
```

模块数量以实际复杂度为准，不为了目录整齐创建空壳文件。

## 5. 数据来源与字段映射

### 5.1 现有 Trace 约定

当前写入路径已经包含：

| Span | 主要内容 |
|---|---|
| `agent.run` | 根执行、结果状态、总 Token、恢复标记 |
| `llm.call` | 供应商、模型、流式标记、尝试次数、TTFT、结束原因、Token |
| `tool.<name>` | 工具名、调用 ID、结果状态、输出字节数 |
| `context.build` / `context.compact` | 两者仍写入 MLflow；产品链路隐藏 `context.build`，保留压缩步骤及其结果 |
| `memory.retrieve` / `memory.write` | 检索数量、注入大小和写入结果 |
| `embedding.generate` | Embedding 模型、批大小和维度 |

现有 Trace 还写入：

- metadata：`mlflow.trace.session = session_id`
- tags：`codeharness.run_id`、`codeharness.workspace_id`
- 根 Span 属性：`codeharness.outcome`、`codeharness.tokens.total`

模型和工具在详情页使用可区分的展示名，不新增埋点字段：

| Span | 既有字段 | 展示名 |
|---|---|---|
| 模型调用 | `finish_reason=tool_calls` | `Model · 规划工具` |
| 模型调用 | `finish_reason=stop` | `Model · 分析并回答` |
| 模型调用 | 其他或缺失 | `Model · 调用` |
| 工具调用 | `codeharness.tool.name` | `Tool · 工具中文名`，例如 `Tool · 列出文件` |

模型与工具的后缀继续保留中文动作说明；`Model` / `Tool` 前缀只用于产品界面区分，不改变 MLflow 原始 Span 名称、类型或数据。

### 5.2 为列表页补充轻量摘要

列表页不能为了显示“工具数、错误数”而加载每条 Trace 的全部 Span。建议在根 Trace 完成时补充少量低基数、可查询的 tags：

| Tag | 示例 | 用途 |
|---|---|---|
| `codeharness.session_id` | `session-uuid` | 会话筛选 |
| `codeharness.run_id` | `run-uuid` | 运行筛选 |
| `codeharness.workspace_id` | `workspace-uuid` | 工作空间筛选 |
| `codeharness.agent.attempt` | `initial` / `resume` | 区分首次执行和恢复执行 |
| `codeharness.outcome` | `completed` / `failed` / `cancelled` | 中文状态和取消识别 |
| `codeharness.model.id` | `qwen-plus` | 模型筛选 |
| `codeharness.tool.count` | `5` | 列表工具数 |
| `codeharness.tool.error_count` | `1` | 列表错误工具数 |
| `codeharness.llm.call_count` | `3` | 列表模型调用数 |
| `codeharness.tool.failed_names` | `run_shell,read_file` | 最多保留前 3 个失败工具名 |

约束：

- tags 是字符串，数值字段仅用于展示和简单筛选，不作为计费依据。
- 失败工具名最多保留 3 个，避免标签无限增长。
- 旧 Trace 缺少新 tags 时显示 `—`，不回填、不伪造为 0。
- 根 Trace 写入失败时，详情仍应可通过 Span 推导；列表允许摘要降级。
- `codeharness.session_id` 是为了筛选新增的 tag，沿用 MLflow 自带 session metadata 不替代它。
- 如果 mlflow 公共 API 对 tag 过滤的行为与预期不一致，要在 POC 阶段收敛，不能靠猜测实现。

### 5.3 一次 Run 可能对应多条 Trace

当前首次执行和中断恢复分别创建根 Trace。也就是说：

- 一个 `run_id` 可能对应 1 条或多条 Trace。
- 概览中的“执行数”统计的是 Trace 段数，不等于唯一任务数。
- 详情必须标识“首次执行 / 恢复执行”。
- 后续如需合并整个 Run 的等待时间和总耗时，应从 CodeHarness Run 记录读取，而不是假设一条 Trace 覆盖完整生命周期。

首期不尝试跨进程续接同一条 MLflow Trace，避免引入复杂的上下文传递和恢复协议。

## 6. 后端查询设计

### 6.1 MLflow 公共接口

查询统一通过 `mlflow.MlflowClient`：

```python
client.search_traces(
    locations=[experiment_id],
    filter_string="status = 'OK' AND timestamp_ms > 1700000000000",
    max_results=50,
    order_by=["timestamp_ms DESC"],
    page_token=cursor,
    include_spans=False,
)

client.get_trace(trace_id)
client.delete_traces(
    experiment_id=experiment_id,
    max_timestamp_millis=cutoff_ms,
)
```

实现前必须用项目锁定版本完成 POC 验证：

1. `locations` 与 `filter_string` 的实际组合语义。
2. `page_token` 是否与同一组筛选条件稳定配合。
3. `tags.<name>` 过滤及带点 tag 的转义规则。
4. `include_spans=False` 时 `token_usage`、`cost`、`status` 是否仍可用。
5. `get_trace()` 返回的 Span 顺序、嵌套关系和纳秒时间字段。
6. 删除条件是否按预期只影响指定 experiment。

如果分页 token 无法稳定复现当前筛选，API 不能假装支持任意跳页。可退化为“基于最后一条时间戳的下一页”，但必须明确顺序和边界，不使用高成本 offset。

在 MLflow 3.18.0 上的本机只读 POC 已确认：

- `status`、`timestamp_ms` 和 `tags.<name>` 过滤均可用；
- `include_spans=False` 时仍能读取 `status`、`execution_time_ms` 和 `token_usage`；
- `get_trace()` 可读取 Span 父子关系、Span 类型、纳秒时间和状态；
- `page_token` 可连续翻页且两页无重复。

仍需固化为自动化测试，并验证“复杂 filter + page token”“删除边界”和新增摘要 tags。`page_token` 是 MLflow 的不透明值，不得解析、持久化为可读游标或展示给用户。

### 6.2 DTO

前端只接收以下稳定结构，不接触 MLflow 原始对象。

```text
TraceSummary:
  trace_id
  timestamp_ms
  duration_ms
  status                 # ok / error / in_progress / unknown
  outcome                # completed / failed / cancelled / unknown
  attempt                # initial / resume / unknown
  run_id
  session_id
  workspace_id
  model
  input_tokens
  output_tokens
  total_tokens
  total_cost
  cost_status            # known / unknown
  tool_count
  tool_error_count
  llm_call_count
  display_name
  error_code
```

```text
TraceDetail:
  trace: TraceSummary
  spans: SpanNode[]

SpanNode:
  span_id
  parent_id
  name
  display_name
  span_type
  status
  start_time_ms
  duration_ms
  depth
  model
  tool_name
  token_usage
  cost
  error_code
  allowed_attributes    # 仅白名单字段
  inputs                # 完整 Span 输入，旧记录可能为空
  outputs               # 完整 Span 输出，旧记录可能为空
```

`inputs` 和 `outputs` 原样进入详情 DTO，由前端在 Span 展开后展示和复制。`allowed_attributes` 仍是低基数诊断字段白名单；完整内容不写入 tags，也不参与筛选。`request_preview`、`response_preview` 和 events 原文不单独映射。

`display_name` 优先读取 Trace tag `mlflow.traceName`，缺失时使用根 Span 名称，再缺失时回退为“Agent 执行”。恢复执行通过 `codeharness.agent.attempt=resume` 标识，不修改原 Trace 名称。

### 6.3 API

保留：

```text
GET /api/observability/status
```

新增：

```text
GET /api/observability/summary?range=24h&workspace_id=...
GET /api/observability/traces?limit=50&cursor=...&status=...&range=...&session_id=...&run_id=...&workspace_id=...&model=...
GET /api/observability/traces/{trace_id}
```

```text
POST /api/observability/cleanup
```

`cleanup` 使用配置中的 `retention_days` 计算截止时间，调用 `MlflowClient.delete_traces()`，返回删除数量、保留天数和截止时间。系统不自动清理，也不设计按用户或角色的额外授权流程；接口继续只接受 loopback，UI 必须二次确认。

#### 概览

```json
{
  "range": "24h",
  "generated_at": "2026-12-07T13:00:00+08:00",
  "source_count": 186,
  "truncated": false,
  "total_executions": 186,
  "success_count": 171,
  "failed_count": 12,
  "cancelled_count": 3,
  "success_rate": 0.919,
  "p50_duration_ms": 8420,
  "p95_duration_ms": 41330,
  "total_tokens": 1284000,
  "tool_calls": 412,
  "tool_success_rate": 0.951,
  "top_failing_tools": [
    {"name": "run_shell", "failed_count": 6}
  ],
  "degraded": false
}
```

#### 执行记录

```json
{
  "items": [],
  "next_cursor": "opaque-token-or-null",
  "has_more": true,
  "degraded": false
}
```

#### 链路详情

返回一个 `TraceDetail`。Trace 不存在时返回 404；监控未就绪时返回 503；查询超时或 MLflow 故障时返回结构化 503，并标记 `degraded=true`。

### 6.4 参数约束

| 参数 | 约束 |
|---|---|
| `range` | `1h`、`24h`、`7d`、`30d`，默认 `24h` |
| `limit` | 1–100，默认 50 |
| `status` | `ok`、`error`、`in_progress` |
| `outcome` | `completed`、`failed`、`cancelled` |
| `cursor` | 不透明字符串，不暴露 MLflow 内部结构 |
| `trace_id` | 只允许合法长度和字符集 |
| 清理保留期 | 使用服务端配置，客户端不能传入任意截止时间 |
| ID 筛选 | 精确匹配，最大长度不超过现有 ID 限制 |
| `model` | 精确匹配，不拼接任意表达式 |

所有过滤条件都先校验，再生成 MLflow `filter_string`，禁止把用户输入直接拼进表达式。

### 6.5 查询实现约束

- FastAPI 路由不得在事件循环中同步执行 `MlflowClient`。
- 使用 `asyncio.to_thread()` 或专用线程池执行阻塞查询。
- 查询超时只结束 HTTP 等待，不能宣称线程已被强制杀死；需要限制单次查询范围和并发。
- 列表查询必须 `include_spans=False`。
- 详情查询只允许单条 Trace，限制最大 Span 数和返回大小。
- 概览使用有界窗口，例如最多读取 2,000 条 Trace；超出时标记 `truncated=true`。
- 概览缓存建议 30 秒，按 `range + workspace_id` 分组。
- 不在业务数据库复制 MLflow Trace，不新增“第二套链路表”。

## 7. 前端信息架构

### 7.1 入口

保留左侧栏现有 `Activity` 图标，并把“监控”做成正式一级入口：

- 页面标题：`Agent 监控`
- 图标始终可见，不再因为状态短暂不可用而消失。
- 未启用时显示“监控未开启”，给出配置说明。
- `degraded` 时显示原因，但保留已能查询的数据。
- 远程访问被拒绝时明确提示“仅允许本机访问”。

当前图标只有在 `status=ready` 时才出现，这是用户看不到入口的原因之一。新方案应把入口显隐与应用状态分离。

### 7.2 页面布局

```text
┌──────────────────────────────────────────────────────────┐
│ Agent 监控      [概览] [执行记录]        最近 24 小时 刷新 │
│ 状态：正常 / 降级 / 未开启                 高级诊断 ↗     │
├──────────────────────────────────────────────────────────┤
│ 执行数   成功率   失败数   P50 耗时   P95 耗时   Token  │
├──────────────────────────────────────────────────────────┤
│ 趋势图 / 状态分布                 工具调用成功率          │
├──────────────────────────────────────────────────────────┤
│ 最近执行记录                                             │
│ 时间  状态  执行  会话  模型  耗时  Token  工具  错误    │
└──────────────────────────────────────────────────────────┘
```

不照搬 MLflow 的导航。首期只保留两个主标签：

- **概览**
- **执行记录**

点击记录进入详情页，返回时保留列表筛选和滚动位置。

### 7.3 概览页

首屏卡片：

- 执行数
- 成功率
- 失败数
- 已取消
- P50 耗时
- P95 耗时
- 总 Token
- 工具调用成功率

辅助区块：

- 最近 24 小时执行趋势
- 成功 / 失败 / 取消分布
- 高频失败工具
- 最近失败执行

首期不引入图表库。用现有 Tailwind 实现轻量柱状条、环形统计或 CSS sparkline，避免为了一个概览增加新的前端依赖。

指标口径必须直接写在页面或 tooltip 中：

- `成功率 = 成功执行 / 有终态的执行`
- `P95` 基于当前查询窗口内可读取的 Trace，不代表全量精确分位数
- `Token` 来自 MLflow 标准字段，缺失时显示 `—`
- 成本未知时显示“未知”，不显示 `$0`
- 数据被截断时显示“基于最近 N 条执行”

### 7.4 执行记录页

列：

| 列 | 说明 |
|---|---|
| 时间 | 本地时区，显示到秒 |
| 状态 | 成功 / 失败 / 已取消 / 进行中 |
| 执行 | `Agent 执行`，恢复执行单独标记 |
| 会话 | 优先显示会话标题，失败时回退 ID 片段 |
| 运行 ID | 可复制，不默认完整展开 |
| 模型 | 模型名 |
| 耗时 | 毫秒/秒自适应 |
| Token | 输入 / 输出 / 总计可展开 |
| 工具 | 调用数和失败数 |
| 操作 | 查看链路 |

筛选：

- 时间范围
- 状态
- 会话
- 运行 ID
- 工作空间
- 模型

交互：

- URL 或组件状态保存筛选。
- 无匹配数据时显示空状态和“清除筛选”。
- 使用游标“加载更多”，不做总页数承诺。
- 行支持键盘打开，错误状态有文字，不只依赖颜色。

### 7.5 执行链路详情

上半部分：中文摘要

- 执行状态
- 开始时间
- 本次执行耗时
- 首次 / 恢复
- 会话、运行、工作空间
- 模型
- Token
- 成本或“未知”
- 工具调用数和失败数

下半部分：Span 树与瀑布图

- 左侧树：按父子关系缩进，显示中文类型和名称。
- 右侧瀑布：Span 相对 Trace 起点的位置和耗时条。
- 错误 Span 使用颜色 + 图标 + 文本三重标识。
- 点击 Span 展开受控元数据，以及完整输入和完整输出；长内容在固定高度区域内滚动和复制。
- 时间轴保留毫秒精度，内部使用纳秒换算。

首期瀑布图用 DOM/CSS 实现即可，不引入复杂可视化框架。Span 数量达到上限时提示“链路过长，仅显示前 N 个步骤”。

### 7.6 状态与降级

| 状态 | UI |
|---|---|
| `off` | “监控未开启” + 配置说明 |
| `starting` | “正在启动监控”，可返回对话 |
| `ready` | 正常显示三页 |
| `degraded` | 显示原因；能查询时继续展示，不能查询时只显示错误 |
| `stopped` | “监控已停止” |
| 查询超时 | 局部错误 + 重试，不清空已有筛选 |
| Trace 不存在 | 详情页 404，不重试 |

任何监控错误都不能自动停止 Agent 或改变对话状态。

### 7.7 原生 MLflow UI

- 不再把 iframe 作为默认产品界面。
- 顶部“高级诊断”在新窗口打开原生 MLflow。
- 入口只在本地会话提供，并提示该页面包含更多技术字段。
- 原生 UI 不可用时，不影响中文监控页。
- 后续是否移除 iframe 组件，由页面替换完成后决定；设计上不再依赖它。

## 8. 中文名称映射

### 8.1 核心术语

| 原术语 | 中文显示 |
|---|---|
| Overview | 概览 |
| Traces | 执行记录 |
| Trace | 执行链路 |
| Span | 执行步骤 |
| Session | 会话 |
| Run | 运行 |
| Experiment | 不展示 |
| Token Usage | Token 用量 |
| Cost | 成本 |
| Latency | 耗时 |
| P50 / P95 | 中位耗时 / 95 分位耗时 |
| Tool Calls | 工具调用 |

### 8.2 状态

| MLflow / 业务值 | 中文 |
|---|---|
| `OK` + `completed` | 成功 |
| `ERROR` + `failed` | 失败 |
| `ERROR` + `cancelled` | 已取消 |
| `IN_PROGRESS` | 进行中 |
| 未知 | 未知 |

取消不能算作系统失败，避免错误率失真。

### 8.3 Span 类型

| 类型 | 中文 |
|---|---|
| `AGENT` | Agent 执行 |
| `LLM` | 模型调用 |
| `TOOL` | 工具调用 |
| `CHAIN` | 执行链路 |
| `RETRIEVER` | 检索 |
| `EMBEDDING` | 向量化 |
| 其他 | 执行步骤 |

### 8.4 工具名

| 工具名 | 中文 |
|---|---|
| `read_file` | 读取文件 |
| `write_file` | 写入文件 |
| `edit_file` | 编辑文件 |
| `list_files` | 列出文件 |
| `grep` | 搜索代码 |
| `run_shell` | 执行命令 |
| `ask_user` | 询问用户 |
| `remember_memory` | 写入记忆 |
| `read_tool_result` | 读取工具结果 |
| 未收录 | 保留原工具名 |

模型名、供应商名和错误码保留原值，避免翻译后无法排查。

## 9. 安全与隐私

### 9.1 完整本地采集

用户明确选择把可观测性用于智能体深度诊断，因此默认开启完整采集：

- 模型 Span 记录实际供应商请求体、完整响应和稳定错误码。
- 工具 Span 记录完整参数、完整结果、调用 ID 和稳定错误码。
- Agent 与追问恢复 Span 记录用户消息、工作空间、会话、最终回答和错误。
- 内容不做字段脱敏、密钥掩码或长度截断；dict、list、dataclass、Pydantic、Path 和 bytes 会转换为可持久化结构。
- 完整内容只保存在本机 MLflow SQLite，不进入低基数 tags，不发送到外部服务。

这会产生敏感数据，包括可能的 Token、环境变量、源码和工具结果。当前使用场景假设单机、单用户、loopback 访问；清理不可恢复，旧记录也不会自动补全内容。

### 9.2 访问边界

- `/api/observability/*` 和 `/observability/*` 只接受 loopback 客户端。
- 服务默认只绑定 `127.0.0.1`；远程使用需要 SSH 转发或未来的鉴权代理。
- 同端口不等于已有认证，不能因为 embedded 模式就开放公网。
- 当前不设计额外清理权限控制；任何能访问本机服务的用户都可以触发手动清理，因此 UI 二次确认只防误操作，不提供多用户隔离。
- API 响应加 `Cache-Control: no-store`。
- 不向前端返回 SQLite 路径、tracking URI、内部异常栈或 MLflow 原始对象。

### 9.3 注入与渲染

- 用户输入先校验，再生成 MLflow filter。
- React 默认转义所有文本；禁止 `dangerouslySetInnerHTML`。
- Trace ID、Run ID 只作为可复制文本，不拼入未校验 URL。
- 原生 MLflow 高级入口使用新窗口和 `noopener`。

## 10. 性能、缓存与降级

### 10.1 查询预算

| 场景 | 约束 |
|---|---|
| 列表 | 单页最多 100 条，默认 50 条，不加载 Span |
| 详情 | 单 Trace 最多返回 500 个 Span |
| 概览 | 最多扫描 2,000 条 Trace |
| 摘要缓存 | 30 秒 |
| 查询超时建议 | 3 秒，具体以本地基准为准 |
| 并发 | 同一浏览器避免重复并发刷新 |

### 10.2 降级策略

- MLflow 未初始化：返回明确状态，不尝试连接未知服务。
- 查询失败：监控页提示错误，Agent 主流程不受影响。
- 概览失败、列表可用：概览局部降级。
- 详情失败：保留列表和摘要，只重试详情。
- 旧 Trace 缺少摘要 tags：显示缺失，不触发逐条 Span 扫描。
- 数据量过大：截断并明确标记，不阻塞页面等待全量结果。

### 10.3 性能验收

在本地 10,000 条 Trace、单条 Trace 100 个 Span 的基准数据下：

- 首屏概览 API 目标 P95 ≤ 2 秒；命中缓存 ≤ 300 毫秒。
- 执行记录第一页 API 目标 P95 ≤ 1 秒。
- 单条详情 API 目标 P95 ≤ 1.5 秒。
- 前端列表首屏不出现明显卡顿。

以上是验收目标，不是当前已实现指标。实现后必须用真实基准记录结果。

## 11. 保留期与手动清理

配置中的 `retention_days` 只决定手动清理的截止时间，不启动定时任务。用户在监控页点击“清理旧记录”后：

1. 前端展示不可恢复警告、保留天数和“系统不会自动清理”的说明。
2. 用户再次点击“确认清理”才发送 `POST /api/observability/cleanup`。
3. 后端使用服务端 retention 配置计算截止时间，调用 `MlflowClient.delete_traces()`，不直接删除 SQLite 行。
4. 删除范围限定当前 experiment；返回删除数量、保留天数和截止时间。
5. 清理失败只返回监控错误，不影响 Agent；成功后在页面顶部显示结果。

不增加自动清理、定时任务、按用户/角色授权或审批队列。后续若支持远程部署，必须在开放接口前补上认证和授权。

## 12. 分期计划与工作量

### 阶段 0：接口 POC 与契约确认（1–2 天）

- 验证 `search_traces` 的 `locations`、filter、page token 和 include_spans 行为。
- 验证详情 Span 顺序、父子结构和时间单位。
- 固化 DTO 和错误码。
- 用临时 SQLite 写集成测试，不依赖用户真实数据。

完成标准：真实 Trace 能稳定查询、分页、读取详情和删除测试数据。

### 阶段 1：后端查询与摘要（3–5 天）

- 增加摘要 tags 和根 Span 计数。
- 新增 DTO、`ObservabilityQueryService` 和三个 API。
- 实现参数校验、缓存、超时和 loopback 限制。
- 补充 DTO 映射、过滤、分页、降级和集成测试。

完成标准：前端可在不加载 Span 的情况下渲染列表；详情可返回中文所需全部字段。

### 阶段 2：中文 UI（4–6 天）

- 监控入口、概览、执行记录和执行详情。
- Span 树与瀑布图。
- 状态、空状态、加载、错误和响应式布局。
- 键盘操作、焦点管理和可访问名称。

完成标准：桌面和 390px 窄屏可用；页面不出现英文原生术语；监控错误不影响对话。

### 阶段 3：清理与加固（2–3 天）

- 手动清理入口和结果反馈。
- 性能测试和查询上限。
- 浏览器视觉验收。
- 更新 ADR、知识文档和使用说明。

### 总工作量

| 角色 | 估算 |
|---|---|
| 后端 | 4–7 人日 |
| 前端 | 4–6 人日 |
| 测试与验收 | 1–2 人日 |
| 合计 | 9–15 人日 |

复杂度主要不在“画页面”，而在查询契约、旧数据兼容、分页、完整内容存储和性能。复用 MLflow 可以省掉存储、协议、索引和迁移，但无法省掉产品层。

## 13. 验收标准

### 功能

- [x] 左侧栏有稳定的“Agent 监控”入口，不因状态短暂变化而消失。
- [x] 概览支持 1h、24h、7d、30d 时间范围。
- [x] 执行记录支持状态、会话、运行、工作空间和模型筛选。
- [x] 列表使用游标分页，不加载全部 Span。
- [x] 详情展示中文摘要、Span 树和瀑布图。
- [x] 失败和取消在 UI 与统计中明确区分。
- [x] 恢复执行标识为单独执行段，不伪装成一条完整 Run。
- [x] 原生 MLflow 只作为高级诊断入口。

### 安全

- [x] API 和原生 UI 对非 loopback 请求返回 403。
- [x] 详情返回值包含完整 Span inputs/outputs，不脱敏、不截断，且只保存在本机 MLflow。
- [x] 返回值不包含 SQLite 路径、tracking URI 或内部异常栈。
- [x] filter 参数不能注入任意表达式。
- [x] 手动清理使用服务端 retention，不在客户端传入任意截止时间，并提供二次确认。

### 可靠性

- [x] MLflow 未启用、启动失败、进程退出或查询超时时，Agent 对话仍能继续。
- [x] 监控查询失败不会触发业务重试或改变 Run 状态。
- [x] 旧 Trace 和新 Trace 都能展示，缺失字段显示未知。
- [x] 查询有数量、时间和响应大小上限。

### 质量

- [ ] 后端新增测试覆盖 DTO 映射、分页、过滤、缓存、降级和删除边界。
- [x] 前端 `type-check`、`lint` 和生产构建通过。
- [x] 桌面与 390px 窄屏完成浏览器验收。
- [x] 键盘可进入列表、打开详情、关闭详情，并返回触发位置。
- [ ] 真实记录性能基准，不把目标值写成已完成结果。

## 14. 风险与待确认问题

| 风险 | 影响 | 应对 |
|---|---|---|
| MLflow 分页 token 行为不稳定 | 筛选后翻页错误 | POC 先验证；失败则使用时间窗口游标 |
| tag 过滤语法与版本相关 | 会话/运行筛选不可用 | 用锁定版本集成测试，不依赖私有路由 |
| 新摘要 tags 只对新数据生效 | 旧记录字段缺失 | UI 显示未知；详情可从 Span 推导 |
| 概览扫描过多 Trace | 查询慢、SQLite 争用 | 有界窗口、缓存、截断提示 |
| 一个 Run 多条 Trace | 统计口径误解 | UI 明示“执行段”，详情显示首次/恢复 |
| 原生 UI 升级破坏 embedded | 完整页面不可用 | 中文查询层只依赖公共 SDK；原生入口可独立关闭 |
| 删除清理误操作 | 诊断数据不可恢复 | 时间阈值、单次上限、审计和确认 |
| 未来远程部署 | 无认证时泄露元数据 | 首期只支持 loopback；远程需独立鉴权代理 |

待确认：

1. MVP 是否必须包含“最近失败执行”和趋势图，还是先做统计卡片。
2. 概览默认时间范围是否使用 24 小时，30 天是否只允许按需查询。
3. 是否需要在执行详情中显示会话标题；如需显示，是否允许只读关联 CodeHarness SQLite。
4. 手动清理是否需要在后续远程部署时增加独立认证和审计。
5. 原生 MLflow 入口是否对所有用户显示，还是放在“高级诊断”二级菜单。
6. 是否将当前 iframe 组件彻底移除，还是保留一个受控的临时备用路径。

## 15. 与现有 ADR 的关系

ADR-019 当前结论是“复用 MLflow 原生 UI，embedded 模式通过同源 iframe 展示”。本设计提出调整：

- MLflow 继续作为唯一 Trace 采集、存储和查询内核。
- CodeHarness 中文监控页成为正式产品界面。
- 原生 UI 降为高级诊断备用入口。
- 不自研第二套 Trace 存储、Exporter 或链路协议。

该调整已记录为 ADR-020；ADR-019 仍保留采集、存储和 embedded 生命周期约束，但其“默认使用原生 iframe”的前端策略已被 ADR-020 修订。

## 16. 实现与验收结果（2026-12-07）

已完成本设计的 MVP 主体：

- 后端新增 `ObservabilityQueryService`、稳定 DTO 和 `/api/observability/summary|traces|traces/{id}`。
- 列表只查 Trace 摘要，不加载 Span；游标为 base64 包装的 MLflow 不透明 token。
- 概览最多扫描 2,000 条 Trace，缓存 30 秒；详情最多返回 500 个 Span。
- 根 Trace 新增执行方式、结果、模型、工具数、失败数、失败工具名和模型调用数 tags。
- 前端新增中文概览、执行记录、详情、筛选、游标分页、Span 树和瀑布图。
- 左侧 `Activity` 入口常驻，原生 MLflow 通过“高级诊断”新窗口访问。
- API 增加 loopback 限制、`Cache-Control: no-store` 和 5 秒查询等待上限。
- 修复深色模式下移动端时间范围选中态不可见、24 小时趋势两端时间无法区分日期、详情返回焦点丢失。

实际验证：

- 后端全量测试 `441 passed, 1 skipped`。
- 可观测性、查询和 Provider 定向测试 `29 passed, 1 skipped`。
- 前端 `type-check`、`lint` 和生产构建通过。
- 在本机 MLflow SQLite 写入唯一临时 Trace，确认模型请求中的示例 Token、完整长文本、工具参数和工具结果在详情中原样显示；验收后按 Trace ID 删除测试记录。
- Chrome 完成执行记录、详情、Span 展开、清理弹窗、取消和 Escape 流程检查。
- 390px 视口下执行记录、详情和清理弹窗可用，内容未横向溢出。
- 键盘流程验证通过：Enter 打开监控与执行记录、Enter 打开详情、Enter 返回列表，焦点恢复到原执行记录行；Escape 关闭监控后焦点回到左侧监控入口。

未完成：

- 尚未用 10,000 条 Trace、单 Trace 100 Span 的基准数据记录 P95。
- 未在 UI 中实际执行删除，以避免清理用户现有记录；删除参数与结果由单元测试覆盖。
- 完整采集后的磁盘增长、备份和敏感数据保护策略仍待后续评估。
