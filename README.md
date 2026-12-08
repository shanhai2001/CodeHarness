# CodeHarness

CodeHarness 是本地优先的 AI Coding Agent 后端，提供 Agent Runtime、工具执行、工作空间、会话、Planner、Memory、Skills、MCP、模型供应商、可观测性、CLI、REST API 和 SSE。

Web 客户端是独立项目 [CodeHarness-Web](https://github.com/shanhai2001/CodeHarness-Web)，当前推荐使用 Web `0.5.x` 连接本后端 `0.4.x`。

## 核心能力

- 多轮 Agent 会话、流式事件、工具调用、审批、取消与恢复
- `read-only`、`workspace-write`、`trusted` 权限模式
- 文件工具、Shell、Skills、MCP 和子 Agent 调度
- SQLite 会话与运行状态、Planner DAG、长期与短期记忆
- OpenAI 兼容模型供应商配置与模型能力发现
- CLI、FastAPI REST API、SSE 和本地 MLflow 监控

## 环境要求

- Python 3.11+
- macOS、Linux 或可运行 Python 的环境
- 可选 Node.js 仅用于独立 Web 前端，后端不依赖 Node.js

## 安装

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[api,dev]'
```

只运行 API 时可使用：

```bash
python -m pip install -e '.[api]'
```

## 启动 API

```bash
cp .env.example .env
codeharness-api --host 127.0.0.1 --port 8888
```

默认地址：

- API：`http://127.0.0.1:8888`
- OpenAPI：`http://127.0.0.1:8888/openapi.json`
- 交互文档：`http://127.0.0.1:8888/docs`
- 健康检查：`http://127.0.0.1:8888/health`

也可以直接运行：

```bash
python -m uvicorn codeharness.api.server:app --host 127.0.0.1 --port 8888
```

## CLI

```bash
codeharness interactive --workspace /path/to/project
codeharness start "检查当前项目并说明结构"
codeharness sessions
codeharness config
```

`run_shell` 默认不可用。启用 `--allow-shell` 时仍要求 `trusted` 权限模式，并对命令逐次审批。审批是授权机制，不是沙箱。

## 配置

### 服务与数据

默认数据目录为 `~/.codeharness`，默认数据库为 `~/.codeharness/app.db`。

```bash
export CODEHARNESS_API_HOST=127.0.0.1
export CODEHARNESS_API_PORT=8888
export CODEHARNESS_API_DATA_DIR=~/.codeharness
export CODEHARNESS_API_DATABASE_PATH=~/.codeharness/app.db
```

### 模型供应商

Web API 路径的模型执行只使用数据库中的供应商和模型配置。请在 CodeHarness-Web 的“设置 → 模型供应商”中配置服务地址、凭据和模型，或通过 `/api/settings/providers` 管理。

`OPENAI_API_KEY`、`CODEHARNESS_MODEL__*` 等环境变量不会自动成为 Web Run 的模型配置；CLI 与 Web 的模型配置来源应按当前实现分别核实。

### CORS

默认允许本机 Vite 开发来源：

```bash
export CODEHARNESS_API_CORS_ORIGINS='http://127.0.0.1:5173,http://localhost:5173'
```

也可以使用 JSON 数组：

```bash
export CODEHARNESS_API_CORS_ORIGINS='["http://127.0.0.1:5173"]'
```

CORS 不是认证机制。只允许明确可信的完整来源，不要使用任意来源通配符。

### 可观测性

```bash
export CODEHARNESS_OBSERVABILITY__ENABLED=false
```

需要本地 Trace 时启用嵌入式模式：

```bash
export CODEHARNESS_OBSERVABILITY__ENABLED=true
export CODEHARNESS_OBSERVABILITY__MODE=embedded
```

监控接口当前只允许后端本机访问。

## 工作空间与安全边界

- 工作空间目录、Git Worktree、Shell、Skills、MCP、模型密钥和 Agent 数据都属于后端运行环境。
- 远程前端选择目录时，选择的是后端机器上的路径。
- 默认只监听 loopback。不要在没有认证、HTTPS 或安全隧道的情况下将可执行 Shell、读写文件或管理密钥的 API 暴露到公网。
- 路径必须位于授权工作空间内；写入操作需要预期哈希；`edit_file` 必须唯一匹配。
- 审批不等于沙箱隔离。

当前版本定位为本地单用户服务。远程访问安全方案未完成前，不应宣称支持安全的跨机器公网部署。

## 测试

```bash
CODEHARNESS_OBSERVABILITY__ENABLED=false pytest -q --no-cov
```

常用快速回归：

```bash
pytest -q --no-cov \
  tests/unit/test_api.py \
  tests/unit/test_api_cli.py \
  tests/unit/test_filesystem_api.py \
  tests/integration/test_agent_web.py
```

当前环境的全量测试可能存在既有分词环境差异和沙箱权限失败，提交前应报告实际结果，不得把跳过或环境失败写成通过。

## API 契约

- REST 契约源：FastAPI 自动生成的 OpenAPI。
- 导出快照：

```bash
python scripts/export_openapi.py --output contracts/openapi.json
```

- SSE 事件、结束和错误语义由后端测试和前端事件客户端共同验证，不依赖 OpenAPI 表达。

## 项目结构

```text
src/codeharness/
├── agent/            # Agent Runtime、模型、节点、工具执行
├── api/              # FastAPI、CLI API 入口、设置与运行接口
├── cli/              # 命令行入口
├── collaboration/    # 子 Agent 与 Worktree
├── context/          # 上下文与长期记忆
├── infrastructure/   # SQLite、配置、凭据和仓储
├── mcp/              # MCP 客户端与管理
├── observability/    # MLflow Trace 与查询
├── planner/          # DAG 任务规划
├── skills/           # Skill 发现、信任和运行
└── workspace/        # 文件系统、路径验证和 Worktree
tests/
├── unit/
├── integration/
└── e2e/
```

## 贡献

参考 `CONTRIBUTING.md` 和 `AGENTS.md`。禁止直接在 `main` 开发；提交前运行相关测试并报告真实结果。

## 仓库

- 后端：https://github.com/shanhai2001/CodeHarness
- 前端：https://github.com/shanhai2001/CodeHarness-Web

## 许可证

MIT License，详见 `LICENSE`。
