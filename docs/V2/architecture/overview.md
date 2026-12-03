# 架构概览

## 五层架构

```
┌─────────────────────────────────────┐
│   Interaction Layer (CLI/API)      │  用户交互
├─────────────────────────────────────┤
│   Agent Layer (Runtime)             │  执行循环
├─────────────────────────────────────┤
│   Context Layer (Builder)           │  上下文构建
├─────────────────────────────────────┤
│   Workspace Layer (Tools/Files)     │  工具执行
├─────────────────────────────────────┤
│   Infrastructure (DB/Events)        │  基础设施
└─────────────────────────────────────┘
```

## 层级职责

### 1. Interaction Layer
**职责**：与用户交互
- CLI 命令解析和输出渲染
- 事件订阅和流式输出
- 用户问题交互（单选、多选、文本输入）

**关键组件**：
- `CliApp` - CLI 入口
- `EventRenderer` - 事件转人类可读输出
- `QuestionRenderer` - 用户交互界面

### 2. Agent Layer
**职责**：Agent 执行循环
- 调用模型生成工具调用
- 串行执行工具
- 管理 LangGraph 状态和检查点

**关键组件**：
- `AgentService` - 管理会话和运行
- `AgentRuntime` - 执行 Agent 循环（基于 LangGraph）
- `ToolExecutor` - 统一工具执行入口

**执行流程**：
```
初始化 → 构建上下文 → 调用模型 
  ↓
获得工具调用 → 验证和授权 → 执行工具
  ↓
收集结果 → 返回模型（循环）→ 完成或等待用户
```

### 3. Context Layer
**职责**：构建模型输入
- 收集系统提示词
- 加载消息历史
- 添加工具定义
- 管理 token 预算

**关键组件**：
- `ContextBuilder` - 组装模型请求
- `HistoryProvider` - 提供消息历史
- `TokenBudget` - 预算管理

### 4. Workspace Layer
**职责**：安全执行工具
- 文件读写（路径检查）
- 命令执行（权限控制）
- 文件搜索

**关键组件**：
- `Workspace` - 工作空间抽象
- `FileSystem` - 文件操作
- `Terminal` - 命令执行
- `ToolRegistry` - 工具注册和发现

**安全边界**：
- 路径必须在工作目录内
- 写入需要预期版本
- 命令需要授权

### 5. Infrastructure Layer
**职责**：数据持久化和事件
- SQLite 数据库（会话、运行、消息、工具记录）
- LangGraph checkpoint（执行状态）
- 事件发布和订阅

**关键组件**：
- `SessionRepository` - 会话数据
- `RunRepository` - 运行状态
- `EventBus` - 事件分发
- `MessageRepository` - 消息历史

## 数据流

### 新任务执行
```
用户输入 → AgentService.start_run()
  ↓
创建 Run 记录（状态：CREATED）
  ↓
AgentRuntime.execute()
  ├─ ContextBuilder 构建请求
  ├─ ModelProvider 调用模型
  ├─ ToolExecutor 执行工具
  └─ 发布事件（tool.started, tool.completed, ...）
  ↓
更新 Run 状态（COMPLETED/FAILED）
```

### 恢复执行
```
用户调用 resume(run_id, answer)
  ↓
AgentService.resume_run()
  ↓
从 checkpoint 恢复 LangGraph 状态
  ↓
继续执行（answer 传给 ask_user 结果）
```

## 关键设计原则

### 1. 分层隔离
- 上层不知道下层实现细节
- 通过接口/Protocol 定义边界
- 每层可独立测试

### 2. 明确责任
- Agent 层不直接访问数据库
- Workspace 层不知道 Agent 存在
- 工具执行通过统一入口

### 3. 安全优先
- 所有工具调用经过验证和授权
- 文件操作有路径和版本检查
- 敏感信息不进入日志

### 4. 可恢复性
- 关键状态持久化
- 工具执行有明确的开始/结束记录
- 崩溃后可诊断状态

## 技术选型理由

| 技术 | 理由 |
|------|------|
| LangGraph | 提供 checkpoint 和 interrupt 能力，适合可恢复的 Agent 循环 |
| SQLite | 轻量级，单机场景足够，无需额外服务 |
| Pydantic | 结构化数据验证，工具参数校验 |
| OpenAI SDK | 兼容多数模型提供商，流式支持好 |

## 部署模型

V0.1 只支持单进程本地部署：
- CLI 进程独占数据库
- 一个工作空间同时只有一个活跃 run
- 通过文件锁防止多进程冲突

未来（V0.4+）可支持：
- 常驻服务 + 多客户端
- 租约机制支持分布式
