# Agent 运行时设计

## 执行循环

Agent 运行时基于 LangGraph StateGraph 实现一个循环：

```
┌─────────────────────────────────────────┐
│          初始化运行                      │
└──────────────┬──────────────────────────┘
               ↓
┌─────────────────────────────────────────┐
│      构建上下文（系统提示+历史+工具）     │
└──────────────┬──────────────────────────┘
               ↓
┌─────────────────────────────────────────┐
│          调用模型                        │
└──────────────┬──────────────────────────┘
               ↓
         [是否有工具调用?]
           ↙         ↘
        否             是
         ↓              ↓
    [完成]      ┌──────────────┐
                │  验证和授权   │
                └──────┬────────┘
                  [授权结果?]
                 ↙      ↓      ↘
            允许    拒绝      询问用户
              ↓       ↓          ↓
           执行    记录错误   [等待用户]
              ↓       ↓          ↓
           记录结果 ←←←←←← 获得答案
              ↓
        [更多工具调用?]
           ↙        ↘
         是           否
          ↓            ↓
      [下一个]    [返回模型] ──┐
                               │
                               └──→ (循环)
```

## LangGraph 状态

```python
class AgentState(TypedDict):
    """Agent 执行状态"""
    
    # 标识
    run_id: str
    session_id: str
    workspace_id: str
    
    # 消息历史
    messages: list[Message]
    
    # 待处理的工具调用
    pending_tool_calls: list[ToolCall]
    
    # 当前迭代次数
    iteration: int
    
    # Token 使用量
    usage: TokenUsage
    
    # 等待用户交互
    pending_interaction: Interaction | None
```

## 节点定义

### 1. Model 节点
调用模型获取响应。

```python
async def model_node(state: AgentState) -> AgentState:
    # 1. 构建上下文
    context = await context_builder.build(
        messages=state["messages"],
        tools=tool_registry.list_tools()
    )
    
    # 2. 调用模型
    response = await model_provider.stream(context)
    
    # 3. 收集响应
    assistant_message = await collect_response(response)
    
    # 4. 更新状态
    return {
        **state,
        "messages": state["messages"] + [assistant_message],
        "pending_tool_calls": extract_tool_calls(assistant_message),
        "iteration": state["iteration"] + 1,
        "usage": state["usage"] + response.usage
    }
```

### 2. Tool 节点
执行一个工具调用。

```python
async def tool_node(state: AgentState) -> AgentState:
    tool_call = state["pending_tool_calls"][0]
    remaining = state["pending_tool_calls"][1:]
    
    # 1. 验证和授权
    decision = await tool_executor.authorize(tool_call, state["workspace_id"])
    
    if decision.action == "ask":
        # 需要用户确认
        return {
            **state,
            "pending_interaction": create_approval_interaction(tool_call)
        }
    
    if decision.action == "deny":
        # 拒绝
        result = ToolResult(status="error", error=decision.reason)
    else:
        # 2. 执行工具
        result = await tool_executor.execute(tool_call, state["workspace_id"])
    
    # 3. 创建结果消息
    result_message = Message(
        role="tool",
        tool_call_id=tool_call.id,
        content=result.content
    )
    
    # 4. 更新状态
    return {
        **state,
        "messages": state["messages"] + [result_message],
        "pending_tool_calls": remaining
    }
```

### 3. Interrupt 节点
等待用户回答。

```python
async def interrupt_node(state: AgentState) -> AgentState:
    # LangGraph 会在这里暂停执行
    # 等待外部调用 resume() 提供答案
    interrupt(state["pending_interaction"])
    
    # 恢复后会接收到答案
    # 这里不需要实际代码，LangGraph 处理
    return state
```

## 路由逻辑

```python
def should_continue(state: AgentState) -> str:
    """决定下一步去哪里"""
    
    # 检查是否需要用户交互
    if state.get("pending_interaction"):
        return "interrupt"
    
    # 检查是否还有待执行的工具
    if state["pending_tool_calls"]:
        return "tool"
    
    # 检查最后一条消息
    last_message = state["messages"][-1]
    
    # 如果是 assistant 消息且没有工具调用，说明完成了
    if last_message.role == "assistant" and not last_message.tool_calls:
        return "end"
    
    # 否则继续调用模型
    return "model"
```

## 图构建

```python
def build_graph() -> StateGraph:
    workflow = StateGraph(AgentState)
    
    # 添加节点
    workflow.add_node("model", model_node)
    workflow.add_node("tool", tool_node)
    workflow.add_node("interrupt", interrupt_node)
    
    # 设置入口
    workflow.set_entry_point("model")
    
    # 添加条件边
    workflow.add_conditional_edges(
        "model",
        should_continue,
        {
            "tool": "tool",
            "end": END
        }
    )
    
    workflow.add_conditional_edges(
        "tool",
        should_continue,
        {
            "tool": "tool",        # 还有更多工具
            "model": "model",      # 返回模型
            "interrupt": "interrupt"  # 需要用户
        }
    )
    
    workflow.add_edge("interrupt", "tool")  # 用户回答后继续工具执行
    
    return workflow.compile(checkpointer=checkpointer)
```

## 执行与恢复

### 新任务执行
```python
async def execute(request: RunRequest, context: ExecutionContext):
    # 初始状态
    initial_state = {
        "run_id": context.run_id,
        "session_id": request.session_id,
        "workspace_id": context.workspace_id,
        "messages": [Message(role="user", content=request.message)],
        "pending_tool_calls": [],
        "iteration": 0,
        "usage": TokenUsage(),
        "pending_interaction": None
    }
    
    # 运行图
    async for event in graph.astream(
        initial_state,
        config={"configurable": {"thread_id": context.thread_id}}
    ):
        yield convert_to_agent_event(event)
```

### 从等待点恢复
```python
async def resume(request: ResumeRequest, context: ExecutionContext):
    # 构建恢复输入（包含用户答案）
    resume_input = Command(
        resume={
            "interaction_id": request.interaction_id,
            "answer": request.answer
        }
    )
    
    # 从 checkpoint 恢复并继续
    async for event in graph.astream(
        resume_input,
        config={"configurable": {"thread_id": context.thread_id}}
    ):
        yield convert_to_agent_event(event)
```

## 限制与保护

### 1. 迭代次数限制
防止无限循环。

```python
MAX_ITERATIONS = 50

def should_continue(state: AgentState) -> str:
    if state["iteration"] >= MAX_ITERATIONS:
        raise RuntimeError("达到最大迭代次数")
    # ... 其他逻辑
```

### 2. Token 预算
防止上下文爆炸。

```python
def model_node(state: AgentState):
    # 检查预算
    if state["usage"].total_tokens > MAX_TOKENS:
        raise RuntimeError("超出 token 预算")
    # ... 执行
```

### 3. 超时保护
防止单个任务运行过长。

```python
async def execute_with_timeout(request: RunRequest, context: ExecutionContext):
    try:
        async with asyncio.timeout(context.timeout_seconds):
            async for event in execute(request, context):
                yield event
    except asyncio.TimeoutError:
        raise RuntimeError("执行超时")
```

## 事件发布

运行时产生的事件：

| 事件类型 | 时机 | 数据 |
|---------|------|------|
| `run.started` | 开始执行 | run_id |
| `message.delta` | 模型流式输出 | text |
| `message.completed` | 消息完成 | message |
| `tool.started` | 工具开始 | tool_name, arguments |
| `tool.completed` | 工具完成 | result |
| `tool.failed` | 工具失败 | error |
| `run.waiting_user` | 等待用户 | question |
| `run.completed` | 执行完成 | - |
| `run.failed` | 执行失败 | error |

## 错误处理

### 模型错误
```python
try:
    response = await model_provider.stream(context)
except ModelError as e:
    # 记录错误，标记运行失败
    yield Event(type="run.failed", data={"error": str(e)})
    raise
```

### 工具错误
```python
try:
    result = await tool.execute(args, context)
except Exception as e:
    # 工具错误转换为工具结果，返回给模型
    result = ToolResult(status="error", error=str(e))
    # 模型可以看到错误并决定如何处理
```

### 授权拒绝
```python
# 授权拒绝不是异常，而是正常的工具结果
if decision.action == "deny":
    result = ToolResult(
        status="error",
        error=f"权限不足: {decision.reason}"
    )
```

## 取消处理

```python
async def execute(request: RunRequest, context: ExecutionContext):
    try:
        async for event in graph.astream(...):
            # 检查取消信号
            if context.cancelled():
                await cleanup()
                yield Event(type="run.cancelled")
                return
            
            yield event
    except asyncio.CancelledError:
        await cleanup()
        yield Event(type="run.cancelled")
        raise
```

## 测试要点

1. **正常流程** - 模型 → 工具 → 模型 → 完成
2. **用户交互** - 触发 ask_user → 等待 → 恢复
3. **权限拒绝** - 工具被拒绝 → 返回错误给模型
4. **迭代限制** - 达到上限 → 失败
5. **错误恢复** - 崩溃 → 从 checkpoint 恢复
