# V0.4 - 服务化与 API

## 目标

将 CodeHarness 服务化，支持：
- 可选的常驻服务
- REST API
- Server-Sent Events (SSE) 实时推送
- 多客户端（CLI 仍可独立运行）

**注意**：V0.4 保持本机单用户模式，不引入分布式复杂度。

## 核心功能

### 1. Agent Service
**目标**：常驻服务管理 Agent 生命周期

**服务模式**：
- **独立 CLI** - V0.1-V0.3 模式，无需服务
- **本地服务** - `codeharness serve` 启动常驻进程
- 服务绑定 `127.0.0.1:8080`（仅本地访问）

**服务职责**：
- 管理 workspace 和 session
- 调度和执行 runs
- 发布事件流（SSE）
- 单执行槽（同时最多 1 个活跃 run）

### 2. REST API
**目标**：标准 HTTP 接口

**核心端点**：

```typescript
// Workspaces
GET    /api/workspaces
POST   /api/workspaces
GET    /api/workspaces/:id

// Sessions
GET    /api/workspaces/:wid/sessions
POST   /api/workspaces/:wid/sessions
GET    /api/sessions/:id

// Runs
POST   /api/sessions/:sid/runs        // 开始新任务
POST   /api/runs/:id/resume           // 恢复等待的任务
POST   /api/runs/:id/cancel           // 取消任务
GET    /api/runs/:id                  // 查询状态
GET    /api/sessions/:sid/runs        // 列出运行

// Events
GET    /api/runs/:id/events           // SSE 事件流

// Interactions
GET    /api/runs/:id/interaction      // 获取待回答问题
POST   /api/runs/:id/interaction      // 提交答案
```

**请求示例**：
```bash
# 创建 workspace
curl -X POST http://localhost:8080/api/workspaces \
  -H "Content-Type: application/json" \
  -d '{
    "name": "my-project",
    "root_path": "/path/to/project",
    "permission_mode": "workspace-write"
  }'

# 开始运行
curl -X POST http://localhost:8080/api/sessions/{sid}/runs \
  -H "Content-Type: application/json" \
  -d '{
    "message": "修复登录bug"
  }'

# 订阅事件（SSE）
curl -N http://localhost:8080/api/runs/{rid}/events
```

### 3. Server-Sent Events (SSE)
**目标**：实时推送运行事件

**SSE 格式**：
```
event: run.started
data: {"run_id":"run_123","timestamp":"..."}

event: message.delta
data: {"text":"正在分析代码..."}

event: tool.started
data: {"tool_name":"read_file","arguments":{...}}

event: run.waiting_user
data: {"question":"是否执行此命令？","options":[...]}

event: run.completed
data: {"status":"completed","usage":{...}}
```

**重连机制**：
- 客户端断开后可重连
- 通过 `Last-Event-ID` 恢复事件流
- 服务端保留最近的事件（有限缓冲）

### 4. 运行调度
**目标**：管理任务队列和执行

**调度策略**（V0.4 简化版）：
- 单执行槽（同时最多 1 个 RUNNING）
- FIFO 队列（先进先出）
- 状态：CREATED → RUNNING → COMPLETED/FAILED/CANCELLED
- 等待用户时状态为 WAITING_USER，不阻塞队列

**队列限制**：
- 最多 32 个待处理任务
- 超过拒绝新任务

## 架构变化

### 服务层架构
```
┌─────────────────────────────────────┐
│   CLI / HTTP Client                 │
├─────────────────────────────────────┤
│   REST API (FastAPI)                │
├─────────────────────────────────────┤
│   AgentService (调度、事件)         │
├─────────────────────────────────────┤
│   AgentRuntime (执行)               │
├─────────────────────────────────────┤
│   Infrastructure (DB、工具)         │
└─────────────────────────────────────┘
```

### CLI 仍可独立运行
```python
# 独立模式（无需服务）
codeharness start "修复bug"

# 服务模式
codeharness serve &              # 启动服务
codeharness client start "修复bug"  # 通过 API 调用
```

## 数据模型变化

### runs 表增加调度字段
```sql
ALTER TABLE runs ADD COLUMN queue_position INTEGER;
ALTER TABLE runs ADD COLUMN scheduled_at TEXT;
```

### 新增 service_state 表
```sql
CREATE TABLE service_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- 存储：
-- - last_event_id (事件序列号)
-- - queue_head (队列头位置)
-- - active_run_id (当前执行的 run)
```

## 接口定义

### REST API 类型
```typescript
// 请求
interface CreateRunRequest {
  message: string;
}

interface ResumeRunRequest {
  answer: Answer;
}

// 响应
interface RunResponse {
  id: string;
  session_id: string;
  status: RunStatus;
  created_at: string;
  updated_at: string;
}

interface EventResponse {
  event_id: string;
  sequence: number;
  type: string;
  data: any;
  timestamp: string;
}
```

### Python API 客户端
```python
class CodeHarnessClient:
    def __init__(self, base_url: str = "http://localhost:8080"):
        self.base_url = base_url
    
    async def create_workspace(self, config: WorkspaceConfig) -> Workspace:
        """创建工作空间"""
        ...
    
    async def start_run(self, session_id: str, message: str) -> Run:
        """开始运行"""
        ...
    
    async def subscribe_events(
        self,
        run_id: str
    ) -> AsyncIterator[Event]:
        """订阅事件（SSE）"""
        ...
```

## 实施计划（9 个工作包）

| ID | 任务 | 前置 | 交付 |
|---|---|---|---|
| P4-01 | 基线验证 | V0.3 | 确认 V0.3 完成 |
| P4-02 | FastAPI 框架 | P4-01 | 基础 API 结构、健康检查 |
| P4-03 | Workspace/Session API | P4-02 | CRUD 端点 |
| P4-04 | Run API | P4-03 | 创建、查询、取消 |
| P4-05 | 调度器 | P4-04 | 队列、单槽执行 |
| P4-06 | SSE 实现 | P4-04 | 事件流、重连 |
| P4-07 | Interaction API | P4-05, P4-06 | 问题/答案端点 |
| P4-08 | Python 客户端 | P4-04, P4-06 | SDK 封装 |
| P4-09 | 系统验证 | P4-07, P4-08 | 完整测试和验收 |

**总计：约 5-6 周**

## 验收标准

### 必须通过
- [ ] CLI 仍可独立运行（无需服务）
- [ ] 服务能启动和停止
- [ ] REST API 所有端点工作
- [ ] SSE 事件实时推送
- [ ] SSE 重连和恢复
- [ ] 单执行槽正确工作
- [ ] 队列限制生效
- [ ] Python 客户端能正常使用

### 性能目标
- API 响应 < 100ms（查询类）
- SSE 事件延迟 < 50ms
- 服务启动时间 < 2s

## 安全考虑

### 认证
- 本地回环访问（`127.0.0.1`）
- 简单 Bearer Token（配置文件）
- 不绑定 `0.0.0.0`（仅本机）

```yaml
service:
  host: 127.0.0.1
  port: 8080
  token: ${CODEHARNESS_TOKEN}  # 可选
```

### CORS
- 默认禁用（本地服务）
- 如需 Web UI，配置允许的源

## 配置示例

```yaml
service:
  enabled: true
  host: 127.0.0.1
  port: 8080
  token: ${CODEHARNESS_TOKEN}
  
  scheduler:
    max_queue_size: 32
    execution_slots: 1
  
  sse:
    keepalive_interval: 30  # 秒
    event_buffer_size: 1000
```

## 技术栈

| 组件 | 技术 |
|------|------|
| Web 框架 | FastAPI |
| ASGI 服务器 | Uvicorn |
| HTTP 客户端 | httpx |
| SSE | sse-starlette |

## 技术风险

| 风险 | 影响 | 缓解 |
|------|------|------|
| SSE 断线重连 | 中 | 事件缓冲和 Last-Event-ID |
| 服务崩溃恢复 | 高 | 持久化状态，启动时恢复 |
| 队列积压 | 中 | 限制队列大小 |

## 未来演进

V0.4 之后可以考虑：
- 多执行槽（并行执行）
- 优先级队列
- 分布式部署（多机）
- WebSocket（双向通信）
- 认证和授权增强
