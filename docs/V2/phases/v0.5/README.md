# V0.5 - Web UI

## 目标

提供 Web 界面，让用户通过浏览器使用 CodeHarness。

**原则**：
- 独立前端仓库（`codeharness-web`）
- 通过 REST API + SSE 与后端通信
- 本地单用户，不支持多租户

## 核心功能

### 1. 页面布局

**三栏布局**：
```
┌─────────┬──────────────────┬─────────────┐
│         │                  │             │
│ 工作空间 │   对话区          │   侧边栏    │
│ 和会话  │                  │   (可选)    │
│         │   - 消息流        │             │
│ (左)    │   - 工具执行      │   - 文件树  │
│         │   - 用户交互      │   - 任务状态│
│         │                  │   - 配置    │
│         │                  │             │
└─────────┴──────────────────┴─────────────┘
```

### 2. 核心页面

#### 工作空间列表
- 显示所有 workspaces
- 创建新 workspace
- 配置权限模式

#### 会话视图
- 左侧：会话列表（可搜索）
- 中间：当前会话的对话历史
- 右侧：会话信息和设置

#### 对话界面
- **消息流**：用户消息、AI 响应、工具执行
- **实时更新**：通过 SSE 流式显示
- **输入框**：发送新消息或回答问题
- **工具可视化**：展示工具调用和结果

#### 交互界面
- **问题展示**：清晰展示 Agent 的问题
- **选项**：单选、多选、文本输入
- **审批**：显示待审批的命令，提供批准/拒绝

#### 运行状态
- 当前状态（RUNNING、WAITING_USER、COMPLETED）
- 进度指示
- Token 使用量
- 执行时间

### 3. 实时功能

**SSE 集成**：
- 自动连接 `/api/runs/:id/events`
- 流式显示模型输出
- 实时更新工具状态
- 断线自动重连

**状态同步**：
- 本地状态管理（React Query）
- 乐观更新
- 冲突处理

## 技术栈

| 层级 | 技术选择 |
|------|---------|
| 框架 | React 18+ |
| 路由 | React Router |
| 状态管理 | TanStack Query (React Query) |
| UI 组件 | shadcn/ui |
| 样式 | Tailwind CSS |
| 构建 | Vite |
| 包管理 | pnpm |
| 类型 | TypeScript |

## 组件设计

### 核心组件

```typescript
// MessageList - 消息列表
<MessageList messages={messages} />

// Message - 单条消息
<Message 
  role="user|assistant|tool"
  content={content}
  toolCalls={toolCalls}
/>

// ToolCall - 工具调用展示
<ToolCall
  name="read_file"
  arguments={{path: "src/main.py"}}
  result={result}
  status="running|completed|failed"
/>

// QuestionDialog - 交互问题
<QuestionDialog
  question={question}
  kind="single_choice|multi_choice|text|approval"
  options={options}
  onSubmit={handleAnswer}
/>

// RunStatus - 运行状态
<RunStatus
  status={status}
  usage={usage}
  elapsed={elapsed}
/>

// WorkspaceCard - 工作空间卡片
<WorkspaceCard
  workspace={workspace}
  onSelect={handleSelect}
/>
```

### 状态管理

使用 TanStack Query：

```typescript
// 获取会话列表
const { data: sessions } = useQuery({
  queryKey: ['sessions', workspaceId],
  queryFn: () => api.listSessions(workspaceId)
});

// 创建运行
const startRun = useMutation({
  mutationFn: (message: string) => 
    api.startRun(sessionId, message),
  onSuccess: (run) => {
    // 订阅事件流
    subscribeEvents(run.id);
  }
});

// SSE 事件流
const { events } = useSSE(`/api/runs/${runId}/events`);
```

## 页面路由

```typescript
/                           # 首页（工作空间列表）
/workspaces/:wid            # 工作空间详情（会话列表）
/sessions/:sid              # 会话视图（对话）
/sessions/:sid/runs/:rid    # 运行详情
/settings                   # 全局设置
```

## API 交互

### 创建并执行任务

```typescript
// 1. 创建会话
const session = await client.createSession(workspaceId, {
  title: "修复登录bug"
});

// 2. 开始运行
const run = await client.startRun(session.id, {
  message: "修复用户登录失败的问题"
});

// 3. 订阅事件
client.subscribeEvents(run.id, (event) => {
  switch (event.type) {
    case 'message.delta':
      appendText(event.data.text);
      break;
    case 'tool.started':
      showTool(event.data);
      break;
    case 'run.waiting_user':
      showQuestion(event.data);
      break;
    case 'run.completed':
      markComplete();
      break;
  }
});
```

### 回答问题

```typescript
// 用户提交答案
await client.resumeRun(runId, {
  answer: userAnswer
});

// 继续订阅事件（同一个 SSE 连接）
```

## 实施计划（10 个工作包）

| ID | 任务 | 前置 | 交付 |
|---|---|---|---|
| P5-01 | 项目初始化 | V0.4 | Vite + React + TypeScript 基础 |
| P5-02 | API 客户端 | P5-01 | TypeScript SDK 封装 |
| P5-03 | 路由和导航 | P5-01 | React Router 设置 |
| P5-04 | 工作空间页面 | P5-02, P5-03 | 列表、创建、选择 |
| P5-05 | 会话管理 | P5-04 | 会话列表、创建 |
| P5-06 | 消息组件 | P5-02 | Message、MessageList |
| P5-07 | SSE 集成 | P5-02 | 事件订阅、重连 |
| P5-08 | 交互界面 | P5-06, P5-07 | 问题、审批 |
| P5-09 | 状态展示 | P5-07 | 运行状态、进度 |
| P5-10 | 打包部署 | P5-04~P5-09 | 构建、部署、文档 |

**总计：约 6-8 周**

## 验收标准

### 必须通过
- [ ] 能创建和管理 workspace
- [ ] 能开始新会话并发送消息
- [ ] 实时显示 AI 响应
- [ ] 工具执行可视化
- [ ] 能回答 Agent 问题
- [ ] 能审批命令
- [ ] SSE 断线重连
- [ ] 响应式设计（桌面优先）

### 用户体验
- [ ] 加载状态清晰
- [ ] 错误提示友好
- [ ] 操作反馈及时
- [ ] 界面直观易用

## 设计示例

### 消息气泡
```
┌─────────────────────────────────────┐
│ User                         10:30  │
│ 修复登录bug                          │
└─────────────────────────────────────┘

┌─────────────────────────────────────┐
│ Assistant                    10:30  │
│ 我来帮你分析登录问题...             │
│                                     │
│ 🔧 read_file                        │
│    path: src/auth/login.py          │
│    ✓ 完成 (120ms)                   │
│                                     │
│ 我发现了问题：第 42 行...           │
└─────────────────────────────────────┘
```

### 审批对话框
```
┌──────────────────────────────────────┐
│ 🚨 需要审批                           │
│                                      │
│ Agent 想要执行以下命令：              │
│                                      │
│  $ rm -rf node_modules               │
│  $ npm install                       │
│                                      │
│ 工作目录：/path/to/project           │
│                                      │
│          [拒绝]  [批准并执行]         │
└──────────────────────────────────────┘
```

## 部署

### 开发模式
```bash
# 前端（端口 5173）
cd codeharness-web
pnpm dev

# 后端（端口 8080）
cd codeharness
codeharness serve
```

### 生产构建
```bash
# 构建前端
cd codeharness-web
pnpm build

# 输出到 dist/
# 部署到静态服务器或与后端一起打包
```

## 技术风险

| 风险 | 影响 | 缓解 |
|------|------|------|
| SSE 浏览器兼容 | 低 | 现代浏览器都支持 |
| 长消息流性能 | 中 | 虚拟滚动 |
| 状态同步复杂 | 中 | 使用 React Query |

## 未来演进

V0.5 之后可以考虑：
- 代码编辑器集成（Monaco Editor）
- Diff 视图
- 文件浏览器
- 任务历史和搜索
- 主题切换（暗色模式）
- 移动端适配
