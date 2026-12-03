# V0.6 - 多 Agent 协作

## 目标

支持将大型任务拆分为多个子任务，由不同角色的 Agent 并行执行。

**核心概念**：
- **Task** - 可拆分的任务单元（有目标、验收标准）
- **Agent 角色** - 不同专长的 Agent（Coder、Reviewer、Tester）
- **并行执行** - 独立任务并行，有依赖的串行
- **Git Worktree** - 隔离工作区，避免冲突

## 核心功能

### 1. 任务规划

**任务拆分流程**：
```
用户需求 
  ↓
Planner Agent 分析
  ↓
生成任务 DAG
  ↓
用户确认/调整
  ↓
开始执行
```

**Task 结构**：
```python
@dataclass
class Task:
    id: str
    title: str
    goal: str                    # 任务目标
    acceptance_criteria: list[str]  # 验收标准
    dependencies: list[str]      # 依赖的任务 ID
    assigned_role: str           # coder, reviewer, tester
    status: TaskStatus           # pending, running, completed, failed
    attempts: int                # 尝试次数
```

**示例任务 DAG**：
```
Task-1: 分析代码
  ↓
Task-2: 修复 Bug A  ←─┐
  ↓                   │ (并行)
Task-3: 修复 Bug B  ←─┘
  ↓
Task-4: 运行测试
  ↓
Task-5: 代码审查
  ↓
Task-6: 合并代码
```

### 2. Agent 角色

**内置角色**：

| 角色 | 职责 | 权限 | 工具 |
|------|------|------|------|
| **Planner** | 拆分任务、规划 | 只读 | read, grep, list_files |
| **Coder** | 编写代码 | 读写 | 全部工具（需审批） |
| **Reviewer** | 审查代码 | 只读 | read, grep, git_diff |
| **Tester** | 执行测试 | 读 + 命令 | read, run_shell |
| **Integrator** | 集成合并 | 读写 + Git | 全部工具 |

**角色配置**：
```yaml
roles:
  coder:
    model: gpt-4
    temperature: 0.7
    instructions: |
      你是一个专业的程序员...
    tools: [read_file, write_file, edit_file, run_shell]
    permission_mode: workspace-write
  
  reviewer:
    model: gpt-4
    temperature: 0.3
    instructions: |
      你是一个代码审查专家...
    tools: [read_file, grep, git_diff]
    permission_mode: read-only
```

### 3. 并行执行

**执行槽**：
- V0.6 支持 2 个并行执行槽（可配置）
- 无依赖的任务可并行
- 有依赖的任务等待前置完成

**调度策略**：
```python
def schedule_next_tasks(tasks: list[Task]) -> list[Task]:
    # 1. 找出所有依赖已完成的任务
    ready = [t for t in tasks 
             if t.status == 'pending' 
             and all_dependencies_completed(t)]
    
    # 2. 按优先级排序
    ready.sort(key=lambda t: t.priority, reverse=True)
    
    # 3. 分配到空闲槽
    available_slots = MAX_SLOTS - current_running_count()
    return ready[:available_slots]
```

### 4. Git Worktree 隔离

**目的**：避免并行任务的文件冲突

**Worktree 管理**：
```bash
# 为每个任务创建独立 worktree
git worktree add /path/to/worktrees/task-123 -b task-123

# 任务执行在 worktree 中
cd /path/to/worktrees/task-123
# ... Agent 操作 ...

# 完成后推送分支
git push origin task-123

# 清理 worktree
git worktree remove /path/to/worktrees/task-123
```

**限制**：
- 同一文件只能被一个任务修改
- 检测到冲突时标记任务失败
- 人工解决冲突

### 5. 集成和发布

**集成流程**：
```
Task-A (branch: task-a) ─┐
Task-B (branch: task-b) ─┼─→ 集成分支 (integration-xxx)
Task-C (branch: task-c) ─┘        ↓
                              运行测试
                                  ↓
                              代码审查
                                  ↓
                           合并到 main (需人工确认)
```

**集成策略**：
- 创建专用集成分支
- 按顺序合并任务分支
- 冲突时停止，请求人工介入
- 测试通过后才能合并到 main

## 数据模型

### tasks 表
```sql
CREATE TABLE tasks (
    id TEXT PRIMARY KEY,
    parent_task_id TEXT,  -- 子任务归属
    title TEXT NOT NULL,
    goal TEXT NOT NULL,
    acceptance_criteria TEXT NOT NULL,  -- JSON array
    dependencies TEXT,  -- JSON array of task IDs
    assigned_role TEXT NOT NULL,
    assigned_run_id TEXT,
    status TEXT NOT NULL,
    attempts INTEGER DEFAULT 0,
    max_attempts INTEGER DEFAULT 2,
    result TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    FOREIGN KEY (parent_task_id) REFERENCES tasks(id)
);
```

### worktrees 表
```sql
CREATE TABLE worktrees (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    path TEXT NOT NULL,
    branch TEXT NOT NULL,
    status TEXT NOT NULL,  -- active, merged, removed
    created_at TEXT NOT NULL,
    removed_at TEXT,
    FOREIGN KEY (task_id) REFERENCES tasks(id)
);
```

## 接口扩展

### TaskCoordinator
```python
class TaskCoordinator:
    async def plan(
        self,
        goal: str,
        context: dict
    ) -> TaskPlan:
        """规划任务"""
        ...
    
    async def approve_plan(self, plan_id: str) -> None:
        """用户确认计划"""
        ...
    
    async def start_execution(self, plan_id: str) -> None:
        """开始执行计划"""
        ...
    
    async def get_status(self, plan_id: str) -> PlanStatus:
        """查询执行状态"""
        ...
```

### WorktreeManager
```python
class WorktreeManager:
    async def create(self, task_id: str) -> Worktree:
        """创建 worktree"""
        ...
    
    async def remove(self, worktree_id: str) -> None:
        """删除 worktree"""
        ...
    
    async def detect_conflicts(
        self,
        worktrees: list[Worktree]
    ) -> list[Conflict]:
        """检测文件冲突"""
        ...
```

## 实施计划（12 个工作包）

| ID | 任务 | 前置 | 交付 |
|---|---|---|---|
| P6-01 | 基线验证 | V0.5 | 确认 V0.5 完成 |
| P6-02 | Task 数据模型 | P6-01 | Schema、Repository |
| P6-03 | 任务规划 | P6-02 | Planner Agent、DAG 生成 |
| P6-04 | 角色系统 | P6-02 | 角色配置、权限 |
| P6-05 | Worktree 管理 | P6-01 | 创建、删除、冲突检测 |
| P6-06 | 并行调度 | P6-02 | 2 槽调度器 |
| P6-07 | Task 执行 | P6-04, P6-05, P6-06 | 分配 Agent、执行、记录 |
| P6-08 | 重试机制 | P6-07 | 失败重试、最大次数 |
| P6-09 | 集成流程 | P6-05, P6-07 | 合并分支、冲突处理 |
| P6-10 | Web UI 增强 | P6-07 | 任务看板、进度可视化 |
| P6-11 | API 扩展 | P6-03, P6-07, P6-09 | Task 相关端点 |
| P6-12 | 系统验证 | P6-08~P6-11 | 完整测试和验收 |

**总计：约 8-10 周**

## 验收标准

### 必须通过
- [ ] 能生成任务 DAG
- [ ] 用户能确认和调整计划
- [ ] 无依赖的任务并行执行
- [ ] 有依赖的任务串行执行
- [ ] Worktree 正确隔离
- [ ] 检测到文件冲突
- [ ] 失败任务能重试
- [ ] 集成分支正确合并
- [ ] 合并到 main 需要人工确认

### 功能测试
- [ ] 3 个并行任务同时执行
- [ ] 任务 A 依赖 B，B 完成后 A 才开始
- [ ] 任务失败后重试
- [ ] 重试次数达到上限
- [ ] 冲突检测和标记
- [ ] 集成测试通过

## 配置示例

```yaml
multi_agent:
  enabled: false  # 默认关闭，显式启用
  max_execution_slots: 2
  max_tasks_per_plan: 16
  default_max_attempts: 2
  
  roles:
    planner:
      model: gpt-4
      temperature: 0.5
      permission_mode: read-only
    
    coder:
      model: gpt-4
      temperature: 0.7
      permission_mode: workspace-write
    
    reviewer:
      model: gpt-4
      temperature: 0.3
      permission_mode: read-only
    
    tester:
      model: gpt-4
      temperature: 0.5
      permission_mode: trusted

worktree:
  base_path: ~/.codeharness/worktrees
  cleanup: manual  # manual, auto
```

## 使用示例

```bash
# 1. 创建计划
codeharness plan "实现用户认证功能"

# 输出任务 DAG，请求确认
# Task-1: 设计数据库 schema
# Task-2: 实现注册接口 (依赖 Task-1)
# Task-3: 实现登录接口 (依赖 Task-1)
# Task-4: 编写单元测试 (依赖 Task-2, Task-3)
# Task-5: 代码审查 (依赖 Task-4)

# 2. 确认并执行
codeharness execute plan-123

# 3. 监控进度
codeharness status plan-123

# 输出：
# Task-1: ✓ 完成
# Task-2: ⚙ 执行中 (Coder)
# Task-3: ⚙ 执行中 (Coder)
# Task-4: ⏸ 等待
# Task-5: ⏸ 等待
```

## 技术风险

| 风险 | 影响 | 缓解 |
|------|------|------|
| Worktree 冲突复杂 | 高 | 人工解决，明确提示 |
| 并行任务调度错误 | 高 | 完善依赖检查和测试 |
| 任务规划不合理 | 中 | 用户确认环节 |
| 集成分支冲突 | 中 | 按顺序合并，冲突停止 |

## 限制

V0.6 的限制：
- 最多 2 个并行执行槽
- 每个计划最多 16 个任务
- 任务最多重试 2 次
- Worktree 不是沙箱（仍在相同用户权限下）
- 不支持跨仓库任务

## 未来演进

V0.6 之后可以考虑：
- 动态调整执行槽数量
- 更智能的任务拆分
- 自动冲突解决
- 任务优先级和抢占
- 跨仓库任务协调
