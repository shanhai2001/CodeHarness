# Web 请求恢复机制

## Agent 提问恢复的事务边界（2026-12-05）

- 现象：用户回答已被接收，但服务在继续执行前退出，运行仍为 `RUNNING`；直接重试可能重复工具副作用。
- 根因：应用运行状态、LangGraph 检查点和工具执行记录分属不同持久化步骤，不能假设三者原子提交。
- 方案：回答、对应工具调用 ID 和状态变更在同一数据库事务中提交；运行持有跨进程文件锁。恢复时先获取锁，核对检查点及已保存回答，并检查对应工具记录。仅在状态可证明安全时继续；工具或模型状态未知时拒绝盲目重试。
- 验证：独立子进程提交回答后立即退出的测试验证可恢复；工具记录为运行中时验证拒绝恢复；另有跨进程锁与真实浏览器恢复检查。


## 问题背景

Web 对话场景中，用户发送消息后可能遇到：
1. 网络连接中断（fetch 失败）
2. 请求超时（60秒未返回）
3. 服务器错误（5xx）
4. 页面关闭或刷新

在这些情况下，前端无法确定请求是否已被服务器处理。如果盲目重试，可能导致重复执行。

## 核心设计

### 1. 状态分类

**确定性拒绝（Definitive Rejection）**：
- 4xx 错误（除了 408 超时）
- 特定的 503 错误："Agent execution is not configured"
- 请求未到达服务器（前端验证失败）

这些情况下，可以确定请求未被处理，允许用户重试。

**状态未知（State Unknown）**：
- 网络错误（fetch 抛异常）
- 请求超时（AbortController）
- 408、5xx 错误
- 响应解析失败（200 但 JSON 无效）

这些情况下无法确定服务器是否处理了请求，需要查询状态后才能决定是否重试。

### 2. Run 持久化顺序

**关键约束**：Run 必须在调用模型前提交到数据库。

```python
# 创建 run 记录
run = Run(id=run_id, status=RUNNING, ...)
await run_repo.create(run)
await db_session.commit()  # ← 这里提交！

# 然后调用模型
response = await model_provider.generate(...)
```

**原因**：
- 如果模型调用后才创建 run，网络中断时前端无法查询状态
- 如果 run 创建失败，整个请求会抛异常，不会调用模型
- 提前提交确保 run_id 可用于状态查询

### 3. 恢复流程

```
用户发送消息
  ↓
创建 Run (RUNNING) → 提交
  ↓
调用模型
  ↓
更新 Run (COMPLETED/FAILED) → 提交
  ↓
返回结果
```

如果任何步骤失败：
1. 前端检测到错误，分类为"状态未知"
2. 显示 RequestRecovery 组件
3. 每 2 秒调用 `GET /api/workspaces/{workspace_id}/runs/{run_id}`
4. 根据返回状态：
   - RUNNING → 继续轮询
   - COMPLETED → 恢复消息到界面
   - FAILED → 显示错误
   - 404 → 请求未到达服务器（但这不应该发生，因为 run 在模型调用前创建）

### 4. 会话切换保护

**场景**：用户发送消息后立即切换到另一个会话。

**保护机制**：
```typescript
// 请求发送前记录上下文
pendingRequestContextRef.current = {
  workspaceId: currentWorkspace.id,
  sessionId: currentSession?.id || null,
};

// 响应返回时验证上下文
const stillInSameContext =
  pendingRequestContextRef.current?.workspaceId === currentWorkspace?.id &&
  pendingRequestContextRef.current?.sessionId === (currentSession?.id || null);

if (!stillInSameContext) {
  // 用户已切换，不更新 UI，但结果已保存在服务器
  console.log('Context switched during request, skipping UI update');
  return;
}
```

**关键点**：
- 使用 `useAppStore.getState()` 获取最新状态，不依赖闭包
- 切换会话不取消请求，服务器继续处理
- 结果保存在原会话中，用户可以稍后查看

## 实现细节

### 超时处理

```typescript
const controller = new AbortController();
const timeoutId = setTimeout(() => controller.abort(), 60000);

try {
  response = await fetch(url, { signal: controller.signal });
  clearTimeout(timeoutId);
} catch (error) {
  clearTimeout(timeoutId);
  if (error.name === 'AbortError') {
    // 超时，状态未知
    throw new ApiError('请求超时，无法确认消息是否已发送', undefined, true);
  }
  // 其他网络错误，状态未知
  throw new ApiError('网络连接失败', undefined, true);
}
```

### 工作空间隔离验证

```python
@app.get("/api/workspaces/{workspace_id}/runs/{run_id}")
async def get_run(workspace_id: str, run_id: str):
    run = await run_repo.get(run_id)
    if not run:
        raise HTTPException(status_code=404)
    
    # 验证 run 通过 session 属于请求的 workspace
    session = await session_repo.get(run.session_id)
    if not session or session.workspace_id != workspace_id:
        raise HTTPException(status_code=404)  # 不泄露 run 存在性
    
    return run
```

## 测试验证

### 关键测试场景

1. **Run 创建顺序**（test_run_created_before_model_call）
   - 验证 `['run_created', 'committed', 'model_called']` 顺序
   - 确保模型失败不影响 run 持久化

2. **跨工作空间隔离**（test_get_run_validates_workspace_ownership）
   - workspace-1 无法查询属于 workspace-2 的 run
   - 返回 404 而非 403，不泄露信息

3. **结构化错误返回**（test_model_failure_returns_structured_error）
   - 模型调用失败返回 200 + `{status: "FAILED", error: "..."}`
   - 不抛 500 异常，前端可以正常处理

4. **会话归属验证**（test_session_validation_for_existing_session）
   - 续聊时 session_id 必须属于 workspace
   - 返回 403 Forbidden

### 前端测试

- RequestRecovery 组件各状态显示正确
- 回调触发时机正确（onRecovered、onFailed、onDismiss）
- 倒计时自动关闭

## 已知限制

### 1. 刷新页面丢失恢复状态

**现象**：用户发送消息后刷新页面，pendingRun 丢失。

**影响**：用户需要手动查看会话历史确认消息是否发送成功。

**未来改进**：
- 使用 localStorage 持久化 pendingRun
- 页面加载时检查是否有未完成的请求
- 显示恢复提示

### 2. 无法取消正在运行的请求

**现象**：用户发送消息后无法停止生成。

**影响**：长时间运行的请求无法中断，浪费资源。

**未来改进**：
- 添加 `POST /api/workspaces/{workspace_id}/runs/{run_id}/cancel` 端点
- 前端显示"停止生成"按钮
- 后端标记 run 为 CANCELLED 状态

### 3. 轮询间隔固定

**现象**：所有请求都以 2 秒间隔轮询。

**影响**：
- 快速响应的请求也等 2 秒
- 慢速响应浪费轮询请求

**未来改进**：
- 自适应间隔：前 10 秒每秒轮询，之后每 5 秒
- 服务器返回预估完成时间，客户端据此调整间隔

## 最佳实践

### 前端

1. **始终区分错误类型**：确定性拒绝允许重试，状态未知需要恢复
2. **验证上下文一致性**：响应返回时检查用户是否还在同一会话
3. **保留用户输入**：状态未知时不清空输入框，方便复制或重试
4. **明确告知用户**：显示具体的错误信息和建议操作

### 后端

1. **Run 先创建后调用**：确保状态可查询
2. **返回结构化错误**：失败时返回 200 + FAILED，不抛异常
3. **验证资源归属**：所有查询端点验证 workspace 拥有权
4. **记录详细日志**：失败时记录 run_id，方便排查

## 参考

- [Web README](/Users/perfectqiao/Documents/7_code/CodeHarness/web/README.md) - Web 架构说明
- [API Server 实现](/Users/perfectqiao/Documents/7_code/CodeHarness/src/codeharness/api/server.py) - 后端 Run 创建逻辑
- [ChatContainer 组件](/Users/perfectqiao/Documents/7_code/CodeHarness/web/src/components/ChatContainer.tsx) - 前端请求处理
- [RequestRecovery 组件](/Users/perfectqiao/Documents/7_code/CodeHarness/web/src/components/RequestRecovery.tsx) - 恢复 UI
