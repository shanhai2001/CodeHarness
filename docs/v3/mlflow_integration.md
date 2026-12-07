# CodeHarness：MLflow 可观测性接入方案

> 文档类型：技术设计与接入实施指南
>
> 状态：接入前设计稿；当前实现与界面方案以 `docs/v3/observability_ui_design.md` 为准
>
> 更新日期：2026-12-07
>
> 文档路径：`docs/v3/mlflow_integration.md`

## 1. 背景与目标

CodeHarness 是 Python 编写的自研 Coding Agent。为降低调试和性能优化成本，需要统一观察 Agent Runtime、模型调用、工具调用、上下文与记忆等执行行为。

本方案只选择 **MLflow** 作为主要可观测性项目，直接复用它的 Python Tracing SDK、SQLite 存储、查询接口、Dashboard 和 Trace Viewer。不再单独引入 OpenInference、OpenLLMetry、Langfuse、Prometheus、Grafana 或 Jaeger，不重复建设监控数据库及监控前端。

部署目标：无需 Docker、云服务、Redis、ClickHouse 或外部数据库；用户只执行现有 CodeHarness 启动命令。优先验证同一 HTTP 服务内挂载 MLflow；若无法稳定实现，经过确认后采用由 CodeHarness 自动管理的 MLflow 本地子进程。**一个启动命令不等于一个运行进程或一个 HTTP Server。** 如果严格限制为单进程单 HTTP Server，子进程方案不符合该限制，不得静默启用。

本文为接入前设计稿；以下模块路径、配置名及接口签名需以当前仓库代码为准，实施时不得照搬示例，不另行重构 Agent Runtime。

## 2. 技术选型与边界

| 功能 | 实现方式 | 本期范围 |
| --- | --- | --- |
| Trace/Span 创建、父子关系、异步上下文传播 | MLflow Tracing SDK | P0 |
| 数据持久化、查询、链路详情 | MLflow Tracking Server + SQLite | P0 |
| 请求量、延迟、错误率、Token、工具调用统计 | MLflow Overview / Traces | P0 |
| 模型成本 | MLflow 原生估算或现有模型价格适配 | P0，无法确定的值标为未知 |
| Context、Memory、SubAgent | 自定义 Span 和属性 | P0 基础埋点，专项聚合后续 |
| 前端入口 | 复用 MLflow 原生 UI | P0 |
| 实时执行状态、审批状态 | 复用 CodeHarness Runtime | P0，不以已落库 Trace 替代 |
| CPU、内存、系统指标、告警 | 不新增监控平台；后续按需扩展 | P1/P2 |
| Agent 质量评估 | MLflow Evaluation | 后续，不在首期启用模型评审 |

MLflow 的 Traces 与传统实验 Runs 不同；首期不要为每次 Agent 执行创建 `mlflow.start_run()`，也不要用 `mlflow.log_metric()` 替代 Span 属性。原生 Dashboard 支持 Trace 和 Tool 级常用统计，但自定义属性不会自动变成专用趋势图。不要将正常执行完成率解释为真实代码修复成功率。

## 3. 总体架构

```mermaid
flowchart TD
    A[CodeHarness Agent Runtime] --> B[MLflow Tracing SDK]
    B --> C[MLflow Tracking Server]
    C --> D[(SQLite)]
    C --> E[MLflow Overview / Traces]
    F[CodeHarness Web UI] -->|监控入口| E
    G[现有启动与关闭流程] --> C
```

只在 Agent、模型、工具、上下文、记忆等已有公共执行边界添加埋点。业务数据仍由原有会话、任务和配置模块负责；MLflow 数据仅用于诊断，不参与任务恢复、权限判定或 Agent 决策。

### 3.1 部署方式的决策顺序

| 模式 | 运行方式 | 风险与约束 |
| --- | --- | --- |
| A：`embedded` | 同一 ASGI 应用、同一 HTTP 端口，目标路径 `/observability/` | 非已确认的公开嵌入 API，必须先通过 PoC |
| B：`managed` | CodeHarness 自动启动本地 MLflow Server | 标准 CLI 较易维护；额外进程和 HTTP 监听，必须明确接受 |
| C：`off` | 不启动 MLflow，不产生 Trace | 默认保底及故障降级 |

首期先使用标准 CLI 完成 SDK、SQLite、UI 的功能验证，再进行 A 的挂载实验。A 未通过时不得声称已实现单服务；B 是否可作为正式方案由项目负责人决定。不要为了强行满足挂载而 fork MLflow 或重写其前端。

## 4. 安装与本地验证

MLflow 使用 Apache-2.0 许可证。官方文档说明 Token 统计需要 MLflow >= 3.2，原生成本功能需要 >= 3.10 并在自托管 Server 安装 `genai` extra。本方案以 `>=3.10,<4` 作为候选版本范围；最终选取与仓库 Python 版本兼容的具体版本并提交 lockfile。不要把可变的版本范围作为生产升级策略。

```bash
# 使用 uv 的项目
uv add 'mlflow[genai]>=3.10,<4'

# 如项目使用 pip，则采用现有 requirements/锁定流程
# pip install 'mlflow[genai]>=3.10,<4'

uv run python -c 'import mlflow; print(mlflow.__version__)'
```

如果项目已有 models.dev 价格适配且不需要 MLflow 原生自动成本计算，可评估去掉 `[genai]`，但应先验证手动成本字段在原生 UI 中是否正常显示。初期以功能可用优先，不额外手动安装其他监控组件。

### 4.1 启动 PoC Server

以下命令适用于 macOS/Linux，并且仅用于本地验证；实际数据路径应复用 CodeHarness 已有的应用数据目录，而非用户工作区。

```bash
DATA_DIR="$HOME/.codeharness/observability"
mkdir -p "$DATA_DIR/artifacts"
chmod 700 "$DATA_DIR"
export MLFLOW_DISABLE_TELEMETRY=true

uv run mlflow server \
  --backend-store-uri "sqlite:///$DATA_DIR/mlflow.db" \
  --artifacts-destination "$DATA_DIR/artifacts" \
  --host 127.0.0.1 \
  --port 5000 \
  --workers 1
```

注意：当 `DATA_DIR` 为绝对路径时，该 SQLite URI 会自然形成 `sqlite:////...`。不要使用相对路径导致工作目录变化时打开另一份数据库。端口 5000 只是建议值，可配置；冲突时应报出可理解的错误，不自动连接未知服务。

```bash
curl -fsS http://127.0.0.1:5000/health
```

在浏览器访问 `http://127.0.0.1:5000`。如果访问远程 CodeHarness 的本地 MLflow 实例，可先使用 SSH 转发，不将监控端口绑定到公网：

```bash
ssh -L 5000:127.0.0.1:5000 user@server
```

### 4.2 独立 Smoke Test

新建临时文件 `mlflow_smoke.py`（不要纳入真实业务路径），在另一个终端运行。示例只生成模拟数据，不请求任何付费模型，也不读取真实代码。

```python
import os
os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")

import asyncio
import mlflow
from mlflow.entities import SpanType

mlflow.set_tracking_uri("http://127.0.0.1:5000")
experiment = mlflow.set_experiment("CodeHarness-PoC")
mlflow.config.enable_async_logging()

async def fake_tool(name: str, fail: bool = False):
    with mlflow.start_span(name=name, span_type=SpanType.TOOL) as span:
        await asyncio.sleep(0.02)
        span.set_attribute("codeharness.tool.name", name)
        if fail:
            span.set_status("ERROR")
            span.set_attribute("codeharness.error.code", "TEST_FAILURE")
        return not fail

async def fake_agent():
    with mlflow.start_span("agent.run", span_type=SpanType.AGENT):
        mlflow.update_current_trace(
            metadata={"mlflow.trace.session": "smoke-session"},
            tags={"codeharness.run_id": "smoke-run"},
        )
        with mlflow.start_span("llm.call", span_type=SpanType.LLM) as span:
            await asyncio.sleep(0.03)
            span.set_attribute("codeharness.model.id", "mock-model")
            span.set_attribute("mlflow.chat.tokenUsage", {
                "input_tokens": 100,
                "output_tokens": 50,
                "total_tokens": 150,
            })
            span.set_attribute("mlflow.llm.cost", {
                "input_cost": 0.0001,
                "output_cost": 0.0002,
                "total_cost": 0.0003,
            })
        await asyncio.gather(
            fake_tool("read_file"),
            fake_tool("run_tests", fail=True),
        )
        await fake_tool("run_tests")

asyncio.run(fake_agent())
mlflow.flush_trace_async_logging()
print(mlflow.search_traces(experiment_ids=[experiment.experiment_id]))
```

```bash
uv run python mlflow_smoke.py
```

验收：`CodeHarness-PoC` 实验出现一条根 Trace；包含一个 LLM Span、三个 Tool Span；两个并行 Tool Span 均归属根 Agent；首次测试调用为 ERROR，最终根 Agent 正常完成；总 Token 为 150，已知估算成本为 0.0003 USD。Overview 的 Usage / Tool Calls 面板应能看到对应统计（注意时间筛选及查询刷新）。示例中成本是人工构造的测试数据，不是真实账单。尚未在本环境执行此 Smoke Test。

## 5. 代码接入位置

建议只增加轻量适配模块；若仓库已有 telemetry 或 lifecycle 模块，优先扩展现有实现。

```text
<existing_python_package>/
  observability/
    __init__.py       # 公共埋点入口
    mlflow_adapter.py # 初始化、span、安全属性写入、flush
    lifecycle.py      # 可选：受管 Server 启停与健康检查
```

无需创建独立 Repository、Exporter、Trace/Span ORM、指标数据库或监控 UI 应用。配置由现有配置系统管理，日志由现有 logging 系统记录。

### 5.1 建议配置

以下为逻辑结构，并非要求更换现有配置文件格式。

```yaml
observability:
  enabled: false            # PoC 通过后再决定是否默认启用
  mode: embedded            # embedded | managed | off
  host: 127.0.0.1           # managed 模式固定为 loopback
  port: 5000                # managed 模式内部监听端口
  experiment_name: CodeHarness
  capture_content: false    # 首期固定 false，不开放全文记录
  retention_days: 30        # 建议值，按磁盘与隐私要求调整
```

数据目录从现有 application data root 派生 `observability/`。配置中不得存放模型 API Key 或任何用户凭证。`enabled=false` 或 `mode=off` 时不启动 Server，不初始化 SDK，不生成 Trace。生产配置若指定 embedded 但实现不可用，应提示并关闭监控（不能自动改为 managed）。

### 5.2 初始化与统一埋点入口

下面是可供实现参考的最小适配代码，不是已经在仓库运行的补丁。应用启动时在后台线程执行初始化，避免同步 I/O 阻塞 Agent 事件循环；子进程或挂载应用通过健康检查之后再初始化 SDK。MLflow 进程全局配置仅在启动时设置一次，避免并发任务互相修改 tracking URI 或 experiment。

```python
# observability/mlflow_adapter.py
import asyncio
import logging
import os
from contextlib import contextmanager, nullcontext

log = logging.getLogger(__name__)
_sdk = None


def initialize(tracking_uri: str, experiment_name: str) -> bool:
    global _sdk
    _sdk = None
    os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")
    try:
        import mlflow
        mlflow.set_tracking_uri(tracking_uri)
        mlflow.set_experiment(experiment_name)
        mlflow.config.enable_async_logging()
        _sdk = mlflow
        return True
    except Exception:
        log.warning("Observability initialization failed")
        return False


def safe_call(fn, *args, **kwargs):
    # 不允许日志携带未清洗的异常消息、请求或工具参数。
    try:
        return fn(*args, **kwargs)
    except Exception:
        log.debug("Observability operation failed")
        return None


def annotate(span, **attrs):
    if span is not None and attrs:
        safe_call(span.set_attributes, attrs)


def mark_error(span, code: str):
    if span is not None:
        annotate(span, **{"codeharness.error.code": code})
        safe_call(span.set_status, "ERROR")


def trace_identity(run_id: str, session_id: str, workspace_id: str):
    if _sdk is not None:
        safe_call(
            _sdk.update_current_trace,
            metadata={"mlflow.trace.session": session_id},
            tags={"codeharness.run_id": run_id,
                  "codeharness.workspace_id": workspace_id},
        )


@contextmanager
def _guarded_span(name: str, span_type: str):
    # 只防护监控逻辑，业务异常必须原样传播，业务不能重跑。
    try:
        cm = _sdk.start_span(name=name, span_type=span_type)
        span = cm.__enter__()
    except Exception:
        yield None
        return

    try:
        yield span
    except asyncio.CancelledError:
        annotate(span, **{"codeharness.outcome": "cancelled"})
        mark_error(span, "CANCELLED")
        raise
    except Exception:
        mark_error(span, "EXECUTION_ERROR")
        raise
    finally:
        # 不把真实异常传给 MLflow，避免自动记录敏感消息/堆栈。
        # ERROR 状态已显式设置；在锁定版本中测试其持久化语义。
        safe_call(cm.__exit__, None, None, None)


def traced_span(name: str, span_type: str):
    if _sdk is None:
        return nullcontext(None)
    return _guarded_span(name, span_type)


def flush():
    if _sdk is not None:
        safe_call(_sdk.flush_trace_async_logging)
```

实施要求：`annotate()` 仅接受白名单字段和已归一化数值/枚举/内部 ID，不接受任意业务对象。上述示例省略了白名单、长度限制、日志限频、故障健康状态与初始化部分失败的资源清理，实现时需补齐。不得将业务异常捕获在 SDK 初始化或进入失败的 fallback 分支中，也不得通过重试监控上下文来重复执行业务操作。

## 6. Agent Runtime 埋点规范

一次实际 Agent 执行对应一个 root Trace（不是整条长期会话，也不是一次 HTTP 请求）。同一个 session 中的多次执行通过 session ID 关联。每次任务重试或暂停后重新调度的新执行拥有独立 run/attempt 标识，并关联原任务；若 Runtime 保持同一执行栈的短暂等待，则继续原 Trace。

```text
agent.run                       AGENT
├─ context.build                CHAIN
│  └─ memory.retrieve           RETRIEVER
│     └─ embedding.generate     EMBEDDING
├─ llm.call                     LLM
├─ tool.read_file               TOOL
├─ tool.run_tests               TOOL   [ERROR]
├─ llm.call                     LLM
├─ agent.subagent               AGENT
│  ├─ llm.call                  LLM
│  └─ tool.edit_file            TOOL
├─ context.compact              CHAIN
└─ tool.run_tests               TOOL   [OK]
```

| 执行边界 | Span Type | 命名方式 | 建议属性（`codeharness.` 前缀） |
| --- | --- | --- | --- |
| Agent Run | AGENT | `agent.run` | run_id、task_id、outcome、iterations、attempt |
| SubAgent | AGENT | `agent.subagent` | agent.kind、agent.id、outcome |
| LLM 请求 | LLM | `llm.call` | provider.id、model.id、attempt、streaming、ttft_ms、finish_reason |
| Tool 调用 | TOOL | `tool.<registry_name>` | tool.name、tool.kind、outcome、output_bytes、exit_code |
| 审批等待 | CHAIN | `approval.wait` | approval.kind、outcome、wait_ms |
| Context 构建 | CHAIN | `context.build` | context.input_tokens、context.window_tokens、context.usage_source |
| Context 压缩 | CHAIN | `context.compact` | context.before_tokens、context.after_tokens、context.strategy、context.trigger |
| Memory 检索 | RETRIEVER | `memory.retrieve` | memory.backend、memory.top_k、memory.result_count、memory.injected_tokens |
| Memory 写入 | CHAIN | `memory.write` | memory.backend、memory.write_count、outcome |
| Embedding 调用 | EMBEDDING | `embedding.generate` | model.id、embedding.dimension、embedding.batch_size |

`span.name` 必须为稳定、低基数的名称；Tool 使用注册名，不使用任意命令字符串或文件路径。`run_id`、`session_id`、`workspace_id` 使用内部不透明 ID。无可用数据时不写相应属性，不使用零值冒充未知。Span 本身已有起止时间，不重复手动计算普通 duration；TTFT、审批等待等专用时间使用单调时钟计算。

### 6.1 Agent 执行入口

```python
from observability.mlflow_adapter import (
    traced_span, trace_identity, annotate, mark_error,
)

async def run_agent(runtime, request):
    with traced_span("agent.run", "AGENT") as span:
        trace_identity(request.run_id, request.session_id, request.workspace_id)
        annotate(span, **{"codeharness.run_id": request.run_id})
        result = await runtime.execute(request)  # 现有真实入口
        # 使用现有 Runtime 的状态枚举，下面的字段仅为示意。
        annotate(span, **{"codeharness.outcome": result.status})
        if result.status == "failed":
            mark_error(span, "AGENT_FAILED")
        elif result.status == "cancelled":
            mark_error(span, "CANCELLED")
        return result
```

根 Span 应在实际 Runtime 执行协程创建，而不是 Web API 的任务提交路由创建。若 Runtime 返回结构化失败而非抛异常，仍需显式标记。子工具失败后恢复并完成任务时，根 Span 可以为 OK，失败工具保持 ERROR。主动取消及超时采用明确 `outcome` 区分；首期若取消标记 ERROR，MLflow 原生错误率会包含取消，不应称之为纯系统故障率。审批拒绝需单独记录，不应误判为工具内部异常。

### 6.2 模型调用与 Token、成本

由于 CodeHarness 已有统一模型供应商配置和 models.dev 元数据，建议在公共 Provider 调用边界手动埋点。**首期不启用 MLflow autolog**：避免双重 LLM Span、重复 Token 聚合及默认 Prompt/输出采集。将来若选择 autolog，必须明确唯一计量边界并验证脱敏。

```python
async def invoke_model(provider, request):
    with traced_span("llm.call", "LLM") as span:
        annotate(span, **{
            "codeharness.provider.id": provider.id,
            "codeharness.model.id": request.model_id,
        })
        response = await provider.invoke(request)
        usage = response.usage  # 映射到现有 normalized usage 对象
        if usage is not None:
            # 只在 input/output 均已知且已归一化时填写完整标准字段。
            if usage.input_tokens is not None and usage.output_tokens is not None:
                annotate(span, **{"mlflow.chat.tokenUsage": {
                    "input_tokens": usage.input_tokens,
                    "output_tokens": usage.output_tokens,
                    "total_tokens": usage.input_tokens + usage.output_tokens,
                }})
        return response
```

实际接入须遵循：

- 标准 Token 属性 `mlflow.chat.tokenUsage` 只写在真正的模型请求 Span；不要把同样的 usage 写在根 Agent、Context Span 或父级逻辑调用上。
- 缓存命中、缓存写入及 reasoning token 使用现有供应商归一化字段；区分包含关系，不将已计入 output 的 reasoning token 再相加。供应商不返回时标为未知。仅部分 usage 已知时可记录独立自定义字段，但不能构造虚假的完整总量。
- 对流式请求，Span 覆盖从发出请求到消费最终 chunk、关闭流或取消的全过程。不能仅包裹返回 async iterator 的函数；应将 span 放在实际消费协程内，或显式管理生命周期。TTFT 指从实际发起请求至首个有效输出 token/chunk，区分首事件和首文本，未收到有效输出时不记录。流结束后读取最终 usage，取消时保留已知部分并标记 incomplete。
- 每次真实供应商请求独立计数；若 SDK 内部隐式重试不可见，应标明仅观测到逻辑请求，不虚构底层 attempt。避免重试导致实际用量漏计或重复。
- 供应商实际返回的账单数据优先；否则复用现有 models.dev/自定义供应商价格，按实际计价规则处理普通输入、缓存读写和输出价格。价格来源、币种及是否估算需记录。不要假设代理供应商使用官方模型价格。
- 已确认完整 USD 成本时，在 LLM Span 写入 `mlflow.llm.cost`，字段为 `input_cost`、`output_cost`、`total_cost`；其他币种不直接填进 USD 字段。未知价格不写零；MLflow 原生 UI 可能将未匹配价格显示为 $0，必须验证并在入口文案中注明不代表免费，必要时增加 `codeharness.cost.status`（known / estimated / unknown）供详情辨别。

### 6.3 工具调用

```python
async def execute_tool(tool, arguments):
    with traced_span(f"tool.{tool.name}", "TOOL") as span:
        annotate(span, **{"codeharness.tool.name": tool.name})
        result = await tool.execute(arguments)
        if not result.ok:  # 根据真实 ToolResult 契约适配
            mark_error(span, "TOOL_FAILED")
        return result
```

文件读写、Shell、MCP 等统一在 Tool Dispatcher 或 Tool Executor 埋点，避免各个具体工具再重复创建同义 Span。Shell 非零退出状态按业务契约判断（例如允许的 grep 无匹配不等于执行异常）。默认不记录命令参数、完整路径、文件内容、工具原始输出或环境变量。审批等待与工具实际执行分别计时。

### 6.4 异步和并发

- 同一个 Run 的并行工具、SubAgent 需要在正确的父 Span 上下文中创建任务并等待结束，禁止根 Span 提前关闭。
- Python asyncio 的任务上下文通常随创建任务传播；线程池、独立进程、延迟队列必须按 MLflow 文档显式传递上下文或建立独立 Trace 并记录关联 ID，不能通过全局 current span 变量共享。
- 不跨长时间持久化暂停保持悬空 Span。任务恢复/新 attempt 使用新的根 Trace，通过业务 ID 关联；真实状态仍由 Runtime 负责。
- 首期至少覆盖两个并发 Agent、并行工具、线程工具（若仓库使用）、模型流式取消、后台任务等实际运行路径的隔离测试。

## 7. 与现有前端集成

在 CodeHarness 左侧导航新增「监控」入口（或复用现有设置/管理入口），直接复用 MLflow 原生 Overview、Traces、Span 详情。不重写 Dashboard 或瀑布图。

| 页面 | 内容 |
| --- | --- |
| Overview / Usage | 执行请求量、延迟分布、错误率、Token、成本（可用时） |
| Overview / Tool Calls | 工具调用量、耗时、成功率及错误 |
| Traces | 执行记录搜索、筛选、Trace 详情与 Span 树 |
| Sessions / Tags（版本支持时） | 会话与工作区关联查询 |

首期 UI 允许独立页面打开；嵌入模式验证通过后才使用同源 `/observability/` 路径。不要依赖未经验证的 iframe 或硬编码内部前端 hash 路由；从 MLflow 实际 UI 复制并验证深链接，再实现“查看执行链路”的跳转。需要时在任务详情增加基于 run_id 的查询入口；无需先实现复杂前端改造。

### 7.1 同服务嵌入 PoC（必须验证）

MLflow 源码包含 FastAPI App 工厂及 Flask/ASGI 兼容实现，但属于版本相关服务端实现细节，官方文档没有承诺可作为第三方 FastAPI 子应用长期稳定挂载。

在固定版本的临时分支验证：

1. 确认 CodeHarness 现有 HTTP 框架；若为 FastAPI，检查固定版本的 `mlflow/server/fastapi_app.py`、CLI 启动参数、后端初始化和 lifespan。使用公共接口优先，不依赖可变的 master 分支。
2. 探索 ASGI mount 与静态路径前缀配置，确保不重复添加 `/observability` 前缀。服务器内部追踪 URI 可选择直接 SQL backend 或经同源 API，具体以固定版本测试结果为准。
3. 验证 SQLite 初始化和 schema migration、健康检查、REST/AJAX 请求、静态 JS/CSS、SPA 刷新、Trace 详情跳转、Dashboard 查询及权限。FastAPI mounted subapp 的 lifespan 不能假定自动执行；检查并接入现有启动关闭流程。
4. 验证 CodeHarness 原有 API/SSE、并发、异常及关闭不受影响；检查 MLflow 非必要路由是否暴露（模型注册、AI Gateway、Artifacts 等），统一鉴权。
5. 只有以上测试通过，才将 `embedded` 标记可用；若依赖大量私有 API 或需要 fork，停止该方向并提交决策记录。

不提供一个未经测试的 `app.mount(..., create_fastapi_app())` 片段作为正式实现，因为仅能构造 ASGI 对象并不代表其路由、数据库及生命周期可以正确运行。MLflow 曾有静态路径前缀覆盖不完整的问题，详见参考资料。

### 7.2 受管子进程（备选，需要接受多进程）

利用现有应用生命周期而非单独运维服务：

- CodeHarness 启动时检查配置、建立数据目录、启动固定版本 MLflow CLI（同一 Python 环境、shell=False），只绑定 127.0.0.1、使用一个 worker。
- 使用启动锁确保单一所有者；reload 或多个 web worker 不可各自启动 Server。端口占用时停止监控启动，不能误连接未知实例。
- 用有限时长的 `/health` 轮询和版本/实例校验确认就绪；后初始化 SDK。启动失败时记录状态，Agent 继续运行。后台运行中失效采用限次重启或禁用，不无限重启。
- stdout/stderr 接入有界日志，不使用无人消费的 PIPE；清理并限制日志体积。
- 关闭时停止接收新任务、等待或取消现有任务，尽力 flush SDK，然后终止本应用拥有的 MLflow 进程树，超时后清理；不杀死用户原有进程。实现针对目标 OS 的进程组管理和异常退出清理。
- 本地用户可打开 loopback UI。若为远程 Web 使用，不直接在浏览器链接用户机器的 localhost；优先 SSH 转发，正式远程集成需由 CodeHarness 的鉴权网关代理所有相关 MLflow UI/API 路径并验证同源路由。不要公开内部端口或假设 iframe 提供权限隔离。

## 8. 安全、稳定性与存储

| 风险 | 必须的控制 |
| --- | --- |
| Prompt、源码、工具输出或 API Key 泄露 | 默认只采集白名单属性；禁用自动输入输出采集；真实异常内容不交给 MLflow 自动记录 |
| 敏感字段进入 Span/Trace event | 对所有 SDK 写入路径进行审计；如开启 autolog 或内容捕获，需独立脱敏方案及针对版本的 Span Processor 验证 |
| 未授权查看/修改监控数据 | loopback + 既有认证授权；远程入口仅授权管理角色；多用户隔离未验证前禁止开放共享监控页面 |
| 监控影响任务执行 | SDK 调用 fail-open、有界异步队列、有限超时，健康状态可见；绝不重跑业务 |
| SQLite 锁、队列积压 | 单实例管理、低并发写入 PoC、观察失败率；用 MLflow 公共 API 而非直接修改内部表 |
| 数据无限增长 | 独立数据目录、可配置保留期、磁盘容量监控、定期删除旧 Trace |
| 升级破坏 DB | 固定版本、先备份再迁移、回滚演练；不自行修改 MLflow schema |
| 额外网络访问 | 设置 `MLFLOW_DISABLE_TELEMETRY=true`，不启用云服务、AI Gateway 或在线评估；验证无非预期出站流量 |

异步 Trace Logging 的队列容量、worker 数和重试时间可用 MLflow 环境变量控制，例如 `MLFLOW_ENABLE_ASYNC_TRACE_LOGGING`、`MLFLOW_ASYNC_TRACE_LOGGING_MAX_QUEUE_SIZE`、`MLFLOW_ASYNC_TRACE_LOGGING_MAX_WORKERS`、`MLFLOW_ASYNC_TRACE_LOGGING_RETRY_TIMEOUT`。以锁定版本的实际默认值及压力测试调整。建议初始队列 1000、worker 2，重试超时需结合故障测试设定；这些配置不能替代 HTTP 请求超时、进程关闭 deadline 或监控健康管理。不要在每次业务请求后同步 flush。

保留期建议 30 天，可通过现有定期维护任务调用 `MlflowClient.delete_traces(experiment_id=..., max_timestamp_millis=..., max_traces=...)` 分批清理指定实验。删除不可逆；先验证截止时间、实验范围和备份。清理后 SQLite 文件不一定立即缩小，需维护窗口处理空间回收。SQLite 适合当前本地或小规模场景，并不承诺满足任意规模的高并发写入。

## 9. 实施步骤

| 阶段 | 任务 | 交付物 / 验收 |
| --- | --- | --- |
| 0：仓库审计 | 检查 `AGENTS.md`、现有 runtime、provider、tool、配置、前端、启动流程及依赖锁 | 实际接入点清单；无重复基础设施 |
| 1：MLflow PoC | 安装锁定版本、启动 SQLite Server、运行 smoke test | 原生 Trace/UI/Dashboard 正常；明确记录实际版本 |
| 2：部署决策 | 验证同 HTTP 服务挂载；不通过时评估受管子进程 | ADR 记录模式、风险及是否接受额外进程 |
| 3：后端接入 | 生命周期、统一埋点入口、Agent/LLM/Tool/Context/Memory | 关闭监控行为不变；链路与指标准确 |
| 4：前端接入 | 增加监控导航及错误提示，复用 MLflow UI | 能打开 Overview 和 Traces；权限、远程访问符合要求 |
| 5：可靠性与发布 | 并发、流式取消、异常、数据脱敏、保留期、资源开销 | 验收测试与运行说明；确认默认开启策略 |

## 10. 测试与验收标准

以下为拟定目标，未进行实际基准测试，性能阈值可根据仓库实际负载调整。

| 编号 | 场景 | 通过标准 |
| --- | --- | --- |
| AC-01 | 依赖与启动 | 无 Docker、无外部 DB；用户使用既有启动命令；实际进程数符合批准模式 |
| AC-02 | Trace 树 | 单次执行一个根 Trace，所有子调用的父子关系和业务 ID 正确 |
| AC-03 | 并发隔离 | 两个 Agent 并发及并行工具不串 Trace，不丢父子关系 |
| AC-04 | 模型流式 | Span 覆盖完整流；TTFT 合理；usage 只聚合一次；取消/失败状态正确 |
| AC-05 | Token / Cost | mock 账单逐项一致，未知不填零，价格来源明确，原生 UI 的未知价格限制有说明 |
| AC-06 | Tool 失败 | 工具返回失败、异常、超时、取消均记录；恢复成功时根状态正确 |
| AC-07 | Dashboard | 实际可查看 Usage、Tool Calls、Traces，计数与预期一致 |
| AC-08 | 数据安全 | 植入模拟密钥、源码、敏感命令、异常内容，确认 DB、API、UI 及日志均无泄露 |
| AC-09 | 故障降级 | 停止 Server、端口冲突、磁盘不足、队列饱和时，Agent 不因监控异常失败或重跑 |
| AC-10 | 生命周期 | 重启后数据可读；正常关停尽力 flush；无遗留监控进程；重复启动不冲突 |
| AC-11 | 访问控制 | 未认证/未授权用户不能访问监控页面和 API；远程模式不公开 loopback 服务 |
| AC-12 | 性能 | 同一确定性 mock workload 对比开关监控：目标 P95 增幅 ≤ 5% 或绝对增加 ≤ 20ms；测量 SDK 与 Server 内存、磁盘增长及 Trace 丢失，记录并评审 |
| AC-13 | 保留期 | 仅删除目标实验中超过保留期的 Trace；仍在保留期内的数据可读 |

建议使用固定的 mock Provider 和 Tool 做至少 100 次运行，分别测量单任务与典型并发；报告实际 Trace 数、Span 数、P50/P95、内存、磁盘以及缺失记录，不使用外部模型延迟掩盖本地埋点开销。监控允许在故障时丢失数据，但正常负载测试应无可解释范围之外的丢失；不能宣传零开销或强一致审计。

## 11. 明确不做的事项

- 不重新开发 Trace/Span 数据库、异步 Exporter、查询后端、指标图表、链路瀑布图。
- 不引入第二套 Agent Observability 框架，不强制 Docker 或独立数据库。
- 不在首期开发复杂告警、分布式指标集群、自动模型评估、执行回放或自定义 Memory Dashboard。
- 不修改现有 Agent 调度算法、权限机制或会话持久化来迁就监控平台。
- 不为了实现严格单服务而承诺未验证的 MLflow 私有 API 可长期兼容。

## 12. 最终决策摘要

采用 MLflow 作为唯一主要可观测性平台，优先复用原生 UI、SDK 和 SQLite 后端。CodeHarness 自研部分限制在公共执行边界埋点、生命周期、配置、访问控制和必要的业务数据映射。先完成标准部署 PoC，再决定是否采用同服务挂载；若不能通过，需要明确接受受管子进程或调整单服务约束。

## 13. 参考资料

以下为编写本方案时核对的公开文档。`latest` 链接会变化，正式开发以锁定版本文档和源码为准。

- [MLflow GitHub（源码和许可证）](https://github.com/mlflow/mlflow)
- [Tracing Quickstart](https://mlflow.org/docs/latest/genai/tracing/quickstart/)
- [Manual Tracing](https://mlflow.org/docs/latest/genai/tracing/app-instrumentation/manual-tracing/)
- [Dashboard Overview](https://mlflow.org/docs/latest/genai/tracing/observe-with-traces/dashboard/)
- [Token Usage and Cost Tracking](https://mlflow.org/docs/latest/genai/tracing/token-usage-cost/)
- [Tracing FAQ（异步日志、存储与删除）](https://mlflow.org/docs/latest/genai/tracing/faq/)
- [Tracking Server](https://mlflow.org/docs/latest/tracking/server/)
- [Tracking Users & Sessions](https://mlflow.org/docs/latest/genai/tracing/track-users-sessions/)
- [Redacting Sensitive Data](https://mlflow.org/docs/latest/genai/tracing/observe-with-traces/masking/)
- [Network Security](https://mlflow.org/docs/latest/self-hosting/security/network/)
- [Usage Tracking（关闭遥测）](https://mlflow.org/docs/latest/community/usage-tracking/)
- [Delete Traces](https://mlflow.org/docs/latest/genai/tracing/observe-with-traces/delete-traces/)
- [MLflow Server ASGI 实现（滚动源码）](https://github.com/mlflow/mlflow/blob/master/mlflow/server/fastapi_app.py)
- [静态前缀覆盖问题 #24473](https://github.com/mlflow/mlflow/issues/24473)
