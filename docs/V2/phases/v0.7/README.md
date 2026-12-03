# V0.7 - 工作流引擎

## 目标

提供可视化的工作流编排能力，支持复杂的自动化场景。

**核心概念**：
- **Workflow** - 结构化的执行流程（YAML/JSON 定义）
- **节点类型** - Agent、条件、循环、人工介入
- **可视化编辑** - 拖拽式流程设计
- **版本管理** - 工作流版本不可变

## 核心功能

### 1. 工作流定义

**DSL 格式**（YAML）：
```yaml
name: code-review-workflow
version: 1.0
description: 自动代码审查流程

variables:
  - name: files
    type: list[string]
    required: true
  - name: severity_threshold
    type: string
    default: "medium"

nodes:
  - id: analyze
    type: agent
    role: reviewer
    prompt: |
      分析以下文件的问题：
      {{files}}
      
      严重程度阈值：{{severity_threshold}}
    output: analysis_result
  
  - id: has_issues
    type: condition
    condition: "analysis_result.issues.length > 0"
    true: notify_team
    false: approve
  
  - id: notify_team
    type: agent
    role: notifier
    prompt: "发送通知：发现 {{analysis_result.issues.length}} 个问题"
    output: notification_sent
  
  - id: approve
    type: approval
    question: "代码审查通过，是否合并？"
    options: ["合并", "取消"]
    output: user_decision
  
  - id: merge
    type: agent
    role: integrator
    condition: "user_decision == '合并'"
    prompt: "合并代码到 main 分支"
```

**节点类型**：

| 类型 | 说明 | 参数 |
|------|------|------|
| `agent` | 执行 Agent 任务 | role, prompt, tools |
| `condition` | 条件分支 | condition, true, false |
| `loop` | 循环（有界） | items, max_iterations, body |
| `parallel` | 并行执行 | branches |
| `approval` | 人工审批 | question, options |
| `webhook` | 调用外部 API | url, method, body |

### 2. 执行引擎

**WorkflowRunner**：
```python
class WorkflowRunner:
    async def execute(
        self,
        workflow: Workflow,
        inputs: dict
    ) -> WorkflowResult:
        """执行工作流"""
        
        # 1. 验证输入
        validate_inputs(workflow, inputs)
        
        # 2. 初始化上下文
        context = ExecutionContext(
            variables=inputs,
            outputs={}
        )
        
        # 3. 执行节点
        current_node = workflow.start_node
        while current_node:
            result = await self.execute_node(current_node, context)
            context.outputs[current_node.id] = result
            
            # 4. 确定下一个节点
            current_node = self.next_node(current_node, result, context)
        
        return WorkflowResult(
            status="completed",
            outputs=context.outputs
        )
```

**控制流**：
```python
# 条件分支
if condition_result:
    next_node = node.true_branch
else:
    next_node = node.false_branch

# 循环
for i in range(min(len(items), max_iterations)):
    await execute_node(loop_body, context)

# 并行
results = await asyncio.gather(*[
    execute_node(branch, context)
    for branch in parallel_branches
])
```

### 3. 可视化编辑器

**Web UI 组件**：
- **画布**：React Flow / Xyflow
- **节点库**：拖拽添加节点
- **连线**：定义执行顺序
- **属性面板**：配置节点参数
- **验证**：实时检查错误（循环、死锁）

**编辑功能**：
- 添加/删除节点
- 连接节点
- 配置参数
- 保存/加载
- 导出 YAML

**画布示例**：
```
┌──────────┐
│  Start   │
└────┬─────┘
     ↓
┌──────────────┐
│ Analyze Code │ (Agent)
└────┬─────────┘
     ↓
┌───────────────┐
│ Has Issues?   │ (Condition)
└───┬───────┬───┘
    │       │
   Yes      No
    ↓       ↓
┌──────┐  ┌────────┐
│Notify│  │ Approve│ (Approval)
└───┬──┘  └────┬───┘
    │          ↓
    │     ┌────────┐
    │     │ Merge  │ (Agent)
    │     └────┬───┘
    ↓          ↓
┌───────────────┐
│      End      │
└───────────────┘
```

### 4. 版本管理

**不可变工作流**：
- 每次修改创建新版本
- 执行时锁定版本
- 可以回滚到旧版本

**版本 Schema**：
```sql
CREATE TABLE workflows (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    version TEXT NOT NULL,
    definition TEXT NOT NULL,  -- YAML/JSON
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(name, version)
);

CREATE TABLE workflow_executions (
    id TEXT PRIMARY KEY,
    workflow_id TEXT NOT NULL,
    inputs TEXT NOT NULL,  -- JSON
    status TEXT NOT NULL,
    result TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    FOREIGN KEY (workflow_id) REFERENCES workflows(id)
);
```

### 5. 集成 V0.6

**复用 TaskCoordinator**：
- Workflow 的 `agent` 节点创建 Task
- 并行节点使用 V0.6 的调度器
- 共享相同的 Agent 角色和权限

**区别**：
- Workflow 是**声明式**（预定义流程）
- V0.6 Multi-Agent 是**动态**（Planner 自动拆分）

## 数据模型

### workflow_executions 扩展
```sql
CREATE TABLE workflow_nodes_state (
    id TEXT PRIMARY KEY,
    execution_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    status TEXT NOT NULL,  -- pending, running, completed, failed, skipped
    input TEXT,
    output TEXT,
    started_at TEXT,
    completed_at TEXT,
    FOREIGN KEY (execution_id) REFERENCES workflow_executions(id)
);
```

## API 接口

### REST 端点
```typescript
// 工作流管理
GET    /api/workflows
POST   /api/workflows           // 创建新版本
GET    /api/workflows/:id
DELETE /api/workflows/:id       // 软删除

// 执行
POST   /api/workflows/:id/execute
GET    /api/workflows/executions/:eid
POST   /api/workflows/executions/:eid/cancel

// 人工介入
GET    /api/workflows/executions/:eid/approval
POST   /api/workflows/executions/:eid/approval
```

## 实施计划（11 个工作包）

| ID | 任务 | 前置 | 交付 |
|---|---|---|---|
| P7-01 | 基线验证 | V0.6 | 确认 V0.6 完成 |
| P7-02 | DSL 设计 | P7-01 | YAML schema、验证 |
| P7-03 | 解析器 | P7-02 | YAML → AST |
| P7-04 | 执行引擎 | P7-03 | 节点执行、控制流 |
| P7-05 | Agent 节点 | P7-04 | 集成 V0.6 Task |
| P7-06 | 条件和循环 | P7-04 | if/for 节点 |
| P7-07 | 并行节点 | P7-05, P7-06 | 并行执行 |
| P7-08 | 持久化和恢复 | P7-04 | 保存状态、恢复 |
| P7-09 | Web 编辑器 | P7-02 | React Flow 画布 |
| P7-10 | API 集成 | P7-04, P7-08 | REST 端点 |
| P7-11 | 系统验证 | P7-07~P7-10 | 完整测试和验收 |

**总计：约 8-10 周**

## 验收标准

### 必须通过
- [ ] 能解析和验证 YAML 工作流
- [ ] 顺序节点正确执行
- [ ] 条件分支正确选择
- [ ] 循环有界执行
- [ ] 并行节点同时执行
- [ ] 人工审批阻塞和恢复
- [ ] 工作流能保存和加载
- [ ] Web 编辑器能设计流程
- [ ] 能导出为 YAML
- [ ] 崩溃后能恢复

### 功能测试
- [ ] 简单线性流程
- [ ] 条件分支流程
- [ ] 循环流程（3 次迭代）
- [ ] 并行流程（2 个分支）
- [ ] 嵌套流程（循环中有条件）
- [ ] 失败重试

## 配置示例

```yaml
workflow:
  enabled: false  # 默认关闭
  max_concurrent_executions: 5
  default_timeout: 3600  # 秒
  
  limits:
    max_nodes: 50
    max_loop_iterations: 10
    max_parallel_branches: 5
  
  storage:
    path: ~/.codeharness/workflows
```

## 使用示例

```bash
# 1. 创建工作流
codeharness workflow create review-flow.yaml

# 2. 列出工作流
codeharness workflow list

# 3. 执行工作流
codeharness workflow run review-flow \
  --input '{"files": ["src/main.py"]}'

# 4. 查看执行状态
codeharness workflow status exec-123

# 5. 查看执行历史
codeharness workflow history review-flow
```

## 工作流示例

### 1. 简单审查流程
```yaml
name: simple-review
nodes:
  - id: review
    type: agent
    role: reviewer
    prompt: "审查代码"
  
  - id: approve
    type: approval
    question: "审查通过，是否合并？"
```

### 2. 并行分析
```yaml
name: parallel-analysis
nodes:
  - id: start
    type: parallel
    branches:
      - id: security
        type: agent
        role: security-checker
      - id: performance
        type: agent
        role: perf-analyzer
  
  - id: aggregate
    type: agent
    prompt: "汇总分析结果"
```

### 3. 循环澄清
```yaml
name: clarification-loop
nodes:
  - id: analyze
    type: agent
    prompt: "分析需求"
  
  - id: loop
    type: loop
    max_iterations: 3
    condition: "has_unclear_points"
    body:
      - id: ask
        type: approval
        question: "请澄清：{{unclear_points}}"
      
      - id: refine
        type: agent
        prompt: "根据澄清更新需求"
```

## 技术风险

| 风险 | 影响 | 缓解 |
|------|------|------|
| DSL 复杂度 | 中 | 保持简单，提供示例 |
| 循环死锁 | 高 | 强制有界循环 |
| 可视化编辑器复杂 | 中 | 使用成熟库（React Flow） |
| 执行恢复复杂 | 高 | 完善测试 |

## 限制

V0.7 的限制：
- 最多 50 个节点
- 循环最多 10 次
- 并行最多 5 个分支
- 不支持递归工作流
- 不支持动态节点生成

## 未来演进

V0.7 之后可以考虑：
- 工作流市场（共享模板）
- 子工作流（模块化）
- 更多节点类型（数据库、API、消息队列）
- 触发器（定时、事件驱动）
- 监控和告警
- A/B 测试分支
