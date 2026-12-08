# CodeHarness Planner 模块设计

## 1. 设计目标

为 Coding Agent 提供可选的、基于 DAG（有向无环图）的动态任务规划能力，支持任务拆分、依赖描述、进度跟踪、动态重规划及后续多 Agent 协作。

采用 Tool-based Planning：由 Main Agent 负责生成计划和执行决策，Planner 负责结构化计划管理及确定性依赖计算。不引入独立 Planner Agent，不强制所有请求先规划，不建设通用工作流引擎。

简单问答、单点修改等任务可以直接执行；复杂开发、跨模块重构、多 Agent 协作等任务建议使用 Planner。模型可以先探索代码库，再决定是否创建计划。

## 2. 总体架构

```mermaid
flowchart TD
    U[用户请求] --> A[Main Agent / Agent Loop]
    A -->|update_plan| P[Planner]
    P --> G[DAG 校验与状态计算]
    P --> S[运行状态存储]
    P --> E[现有事件流]
    G -->|ready / waiting / blocked| A
    A --> T[普通工具]
    A --> D[SubAgent Scheduler]
    D --> W[Git Worktree Manager]
    T -->|执行反馈| A
    D -->|执行反馈| A
    S --> C[Context Manager]
    C --> A
    E --> UI[Web / CLI]
    E --> L[Langfuse 观测]
```

| 组件 | 职责 |
|---|---|
| Main Agent | 理解需求、拆分任务、决定执行顺序、选择工具、委派任务、根据反馈重规划 |
| Planner | 维护 DAG、校验依赖、计算任务状态、保存计划 |
| Agent Runtime | 运行 Agent Loop，管理模型与工具调用生命周期 |
| SubAgent Scheduler | 创建、运行、取消子 Agent，返回执行结果 |
| Worktree Manager | 隔离并行写入，提供变更集成能力 |
| Context Manager | 将最新有效计划注入模型上下文 |
| Web / CLI | 展示任务及进度 |

Planner 不直接调用模型，不负责实际执行代码、不管理子 Agent 进程、不自动调度 DAG 节点。

## 3. 数据模型

### 3.1 任务与计划

建议采用 Pydantic 数据模型（具体版本与项目现有依赖保持一致）。

```python
from enum import Enum
from pydantic import BaseModel, Field


class TaskStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class PlanTask(BaseModel):
    id: str
    description: str
    status: TaskStatus = TaskStatus.PENDING
    depends_on: list[str] = Field(default_factory=list)


class Plan(BaseModel):
    tasks: list[PlanTask] = Field(default_factory=list)
```

运行时另外保存 plan 所属 run_id 和 revision（服务端递增版本号），用于状态隔离、事件排序和恢复。任务 ID 在同一计划内唯一，并在重规划时保持稳定，不复用已删除任务的 ID。第一版不要求优先级、耗时估计、负责人、嵌套任务、资源预算等字段。

### 3.2 状态定义

| 持久化状态 | 含义 |
|---|---|
| pending | 尚未开始，或等待重新执行 |
| in_progress | 正在执行 |
| completed | 成果达到当前任务完成条件，且依赖已满足 |
| failed | 本次执行失败，等待 Main Agent 决定如何处理 |
| cancelled | 不再执行该任务 |

| 派生状态 | 计算规则 |
|---|---|
| ready | pending 且全部直接依赖为 completed（无依赖时也成立） |
| blocked | pending 且存在直接或传递的 failed/cancelled 前置任务 |
| waiting | 其他 pending 任务，等待前置任务完成 |

派生状态不存储，通过 DAG 实时计算。计算时 blocked 优先于 waiting。完成数量不等同于任务成功率，取消和失败需要分别展示。

## 4. DAG 任务依赖

### 4.1 示例

以实现 MCP 管理功能为例（依赖关系仅用于展示，实际由模型结合代码库确定）：

```mermaid
flowchart TD
    T1[T1 分析架构] --> T2[T2 实现 MCP 后端]
    T1 --> T3[T3 实现配置存储]
    T2 --> T4[T4 实现前端页面]
    T3 --> T4
    T2 --> T5[T5 编写后端单元测试]
    T4 --> T6[T6 集成测试]
    T5 --> T6
```

T1 完成后 T2、T3 可成为执行候选；T2 完成后 T5 可以开始，不必等待 T4；T6 等待 T4、T5 完成。传递依赖已隐含 T2、T3，不必重复添加边。

`depends_on` 表示必须完成的前置任务，不是建议顺序。无依赖边仅意味着不存在已声明的先后约束，不代表一定适合并行写入。

### 4.2 图校验

每次更新计划时，先校验完整候选图，再原子替换当前计划：

- ID 非空且唯一；描述非空。
- 依赖引用必须存在；禁止自依赖和重复依赖。
- 使用拓扑排序检测循环依赖。
- `in_progress` 和 `completed` 任务的所有直接依赖必须为 `completed`。
- 不允许静默删除正在执行或已完成的任务；正在执行的任务必须先协调执行方再变更其状态或依赖。
- 无效更新返回明确错误，原计划保持不变。

可采用 Python 标准库 `graphlib.TopologicalSorter` 实现环检测及拓扑排序，不必引入 NetworkX、图数据库或工作流框架。拓扑排序和一次全图状态计算复杂度为 O(V+E)，V 为任务数量，E 为依赖边数量。

### 4.3 状态计算与执行约束

按拓扑顺序遍历节点：已完成任务满足后续依赖；失败或取消任务使尚未执行的后继任务阻塞，并沿依赖链传播。失败任务重新置为 pending 后，重新计算受影响节点。

Planner 的 ready 集合用于提供执行建议。第一版不拦截普通文件或 Shell 工具调用，因为它们并不一定对应某个任务 ID。后续与子 Agent 调度集成时，对于显式绑定 task_id 的委派请求，应校验任务 ready、未重复委派；不绑定任务的普通 Agent 行为仍按原有运行规则处理。

## 5. 模型工具接口

### 5.1 `update_plan`

第一版仅暴露一个工具，用于创建计划、更新进度和动态重规划。参数采用完整快照替换，而不是设计多个 CRUD 工具。

```json
{
  "explanation": "架构分析完成，开始实现后端与配置模块",
  "plan": [
    {"id": "T1", "description": "分析代码架构", "status": "completed", "depends_on": []},
    {"id": "T2", "description": "实现 MCP 后端", "status": "pending", "depends_on": ["T1"]},
    {"id": "T3", "description": "实现配置存储", "status": "pending", "depends_on": ["T1"]},
    {"id": "T4", "description": "实现前端页面", "status": "pending", "depends_on": ["T2", "T3"]},
    {"id": "T5", "description": "编写后端单元测试", "status": "pending", "depends_on": ["T2"]},
    {"id": "T6", "description": "执行集成测试", "status": "pending", "depends_on": ["T4", "T5"]}
  ]
}
```

`explanation` 为可选的简短变更说明。run_id 由运行时注入，不允许模型选择其他运行实例的计划。

成功返回：

```json
{
  "success": true,
  "revision": 1,
  "ready_tasks": ["T2", "T3"],
  "waiting_tasks": ["T4", "T5", "T6"],
  "blocked_tasks": [],
  "progress": {"completed": 1, "total": 6}
}
```

失败返回示例（错误码需适配项目统一错误协议）：

```json
{
  "success": false,
  "error": {"code": "PLAN_CYCLE", "message": "任务 T2 与 T4 存在循环依赖"}
}
```

其他建议错误类型：重复任务 ID、未知依赖、非法任务状态、运行中任务修改冲突。

### 5.2 并发与一致性

同一 run 的计划仅由 Main Agent 更新；子 Agent 返回结果，不直接修改主计划。同一 run 的 update_plan 调用串行处理，避免完整快照相互覆盖。成功更新后递增 revision，再发布事件。若现有 Runtime 不能保证串行调用，应禁用此工具的并行执行或增加版本比较机制，不能仅依赖数据库写入锁来防止旧快照覆盖新状态。

## 6. 动态重规划

计划不是固定工作流。Main Agent 可以根据工具结果增加任务、调整尚未执行的任务依赖、取消不再需要的任务、重试失败任务。

例如 T2 实现 MCP 时发现需要先重构工具注册模块：

```mermaid
flowchart LR
    T1[分析架构] --> T4[新增：重构工具注册]
    T4 --> T2[实现 MCP]
    T2 --> T3[测试]
```

如果 T2 已在执行，先停止或协调对应执行方，将 T2 恢复为 pending，再加入 T4 作为前置依赖。不能仅修改计划就认为子 Agent 已停止。保留已完成任务与稳定 ID；如果已完成成果因需求变更而失效，优先新增修复任务，并在必要时显式重开受影响任务、同步调整后继状态，保证 DAG 一致性。

第一版建议仅允许删除尚未执行且不再被引用的任务，其他不需要继续的任务标记 cancelled。取消前置任务不会自动视为完成；Main Agent 应通过重规划显式移除不再必要的依赖。

## 7. 与子 Agent 及 Git Worktree 集成

这是 DAG 的重要应用场景，但不要求第一阶段实现自动调度。

1. Main Agent 调用 update_plan 获得 ready_tasks。
2. Main Agent 判断任务是否适合委派、是否存在文件或接口冲突。
3. 调用子 Agent 调度工具，后续可附带 task_id。
4. 调度模块按现有策略建立 Git Worktree 并执行。
5. 子 Agent 返回任务结果、变更位置和测试结果。
6. Main Agent 审查并集成变更，必要时解决冲突，再更新任务状态。
7. Planner 重新计算 ready_tasks，Main Agent 继续执行或重规划。

关键约束：子 Agent 执行成功不等同于 DAG 任务已完成。若后继任务依赖其代码成果，则必须先确保成果已集成到后继执行方可访问的代码版本。Worktree 解决写入隔离，不解决语义冲突或合并冲突。第一版不建设文件锁、自动冲突预测、自动合并或 DAG 并行调度算法。

## 8. 持久化、上下文与事件

### 8.1 持久化

复用现有运行状态存储，以 run_id 隔离计划，保存最新 Plan 快照和 revision。第一版不额外引入数据库服务或独立历史版本表。无计划的 run 不必创建计划记录。

对于支持恢复的 run，恢复最新计划，并与实际工具及子 Agent 执行状态对账；不得因计划显示 in_progress 就自动重新执行有副作用的任务。无法确定执行结果时，由 Main Agent 检查后决定后续操作。后续新 run 默认不继承旧 run 计划，除非已有显式任务恢复机制。

### 8.2 上下文管理

每次模型推理可通过现有 Context Manager 注入最新计划的紧凑表示，至少包含任务 ID、描述、状态、依赖和当前可执行任务。仅注入最新有效快照，避免累计重复计划；上下文压缩后从运行状态重新恢复，不依赖聊天历史或长期记忆检索。

### 8.3 事件与监控

复用现有事件通道，建议事件名 `plan.updated`，载荷包含 run_id、revision、完整计划、派生状态。Web/CLI 根据 revision 忽略旧事件，重连后获取最新快照。Langfuse 复用现有工具调用追踪，记录计划更新成功/失败和任务统计；不需要独立监控服务。

持久化是事实来源；事件推送失败不应回滚已成功保存的计划，客户端应通过现有状态同步机制恢复。

## 9. 前端展示与 Plan Mode

P0：聊天界面显示任务列表、状态、前置依赖、完成进度；无计划时不显示。CLI 使用现有输出机制展示简洁计划。建议显示依赖 ID 或任务名称以及等待/阻塞原因。

P1：提供只读 DAG 图形化视图，复用现有前端技术栈，暂不开发拖拽编辑器。

Plan Mode 与 Planner Tool 独立：Plan Mode 是用户主动切换的只读规划模式，通过工具权限与提示词实现，输出完整实施方案，待用户确认后进入执行模式；Planner Tool 则允许执行中的 Main Agent 自主管理任务图。Plan Mode 可作为后续独立功能，不是 DAG Planner 的上线前置条件。

## 10. System Prompt 策略

仅在 Planner 启用时注册工具并注入对应提示词。建议提示词包含以下规则：

- 简单任务直接完成；多步骤、跨模块、涉及并行协作的复杂任务建议创建计划。
- 可以先探索代码库再规划；只声明真实前置依赖，不为了排序而构造虚假依赖边。
- 计划应简洁、可验证，任务粒度与实际开发工作相匹配。
- 开始任务、完成任务、出现失败或需求变化时及时更新计划；不能将尚未验证的成果标记为完成。
- 优先选择 ready 任务；并行执行前检查实际代码冲突和成果共享条件。
- 计划可动态调整，不能让过时计划阻止解决用户问题。

不引入额外任务复杂度分类器，不强制每轮模型调用都更新计划。

## 11. 建议目录结构

```text
src/codeharness/
└── planner/
    ├── __init__.py
    ├── models.py    # Plan、PlanTask、TaskStatus
    ├── graph.py     # 依赖校验、拓扑排序、派生状态
    ├── manager.py   # 更新、状态管理、持久化与事件衔接
    └── tools.py     # update_plan 工具注册与参数转换
```

实际目录、工具协议、存储接口、事件名称需以仓库现有约定为准。若 manager 和 tools 的职责可直接由已有组件承担，不必为满足目录结构强行创建抽象层。

配置建议：`planner.enabled` 布尔开关（名称及位置待与现有配置系统对齐），用于关闭工具注册和相应提示词，便于不同模型的消融实验。初始可在开发环境启用；正式默认策略由评估结果决定。

## 12. 开发计划与验收标准

| 阶段 | 优先级 | 实现内容 | 验收标准 |
|---|---|---|---|
| 1 | P0 | 数据模型、DAG 校验、派生状态 | 正确识别环、无效依赖、ready/waiting/blocked |
| 2 | P0 | update_plan 与运行时集成 | 模型能创建、更新和重规划；错误更新不破坏原计划；开关生效 |
| 3 | P0 | 持久化、上下文恢复、事件 | 重载后计划一致；压缩后恢复；不同 run 隔离 |
| 4 | P0 | Web/CLI 任务列表 | 正确展示进度、依赖与阻塞，重连后状态一致 |
| 5 | P1 | 子 Agent / Worktree 集成 | 绑定任务的委派满足依赖；变更集成后解锁后继任务 |
| 6 | P1 | 只读 DAG 可视化、Plan Mode | DAG 展示正确；规划模式不能修改普通项目文件 |

P0 完成即可交付可用 Planner，不需要等待子 Agent 或 Plan Mode 完成。

## 13. 测试方案

### 13.1 工程正确性测试（必须）

这部分是模块单元测试和集成测试，不属于需要自建数据集的模型能力基准。

| 测试场景 | 预期结果 |
|---|---|
| 空计划、单节点、链式、菱形 DAG | 校验成功，状态计算正确 |
| 自依赖、循环依赖、重复 ID、未知依赖 | 拒绝更新，旧计划不变 |
| 多前置任务仅部分完成 | 后继仍 waiting |
| 前置失败或取消 | 直接及传递后继 blocked |
| 失败任务重试并完成 | 后继按依赖条件解锁 |
| 完成任务仍存在未完成依赖 | 拒绝非法状态 |
| 删除被引用任务、修改运行中任务依赖 | 拒绝不一致更新 |
| 上下文压缩、运行恢复、不同 run 并行 | 状态恢复且无串扰 |
| 事件重复、乱序、客户端重连 | 客户端以最新 revision 为准 |
| Planner 禁用 | 不注册工具，不注入规划提示词 |
| 子 Agent 完成但变更尚未集成（P1） | 不提前解锁依赖该成果的任务 |

### 13.2 Agent 性能评估（独立于工程测试）

遵循项目已有原则：优先公开基准，其次改造公开基准，暂不自建模型能力基准。建议使用 SWE-bench Verified 的固定任务子集进行初步消融，资源允许时扩展至完整集合。

| 实验组 | 配置 |
|---|---|
| A | 禁用显式 Planner，保留模型隐式规划 |
| B | 启用 DAG Planner，模型自主调用 |
| C（可选） | 启用无依赖任务列表版本，与 B 对比 DAG 的增量价值 |

固定模型版本、思考配置、工具权限、环境、预算和样本，尽可能重复运行。记录任务解决率、Token 消耗、模型/工具调用次数、耗时、规划调用频次、非法依赖次数及重规划频次。报告样本规模和实验波动，不以单次表现得出普遍结论。

SWE-bench Verified 衡量端到端代码修复效果，不提供可直接用于判断 DAG 拆分正确性的标准任务图；不要将其描述为 Planner 专项基准。专项公开基准的筛选和适配留给项目统一评估方案。

## 14. 明确不实现的功能

- 独立 Planner Agent 或独立规划模型。
- 通用 DAG 自动调度引擎、关键路径分析、时间与成本预测。
- 自动任务重试、自动优先级分配、任务复杂度分类模型。
- 图数据库、独立 Planner 服务、分布式工作流框架。
- 任务图编辑器、复杂嵌套任务、额外长期记忆系统。

## 15. 设计结论与待确认事项

第一版采用 Main Agent + `update_plan` + DAG 状态管理的轻量方案。DAG 负责表达真实依赖和计算可执行集合，Main Agent 负责决策，Runtime 和 SubAgent Scheduler 负责执行。依赖关系属于 P0，图形化展示和多 Agent 集成属于 P1。

本方案沿用此前讨论的 CodeHarness 架构方向，但未读取或验证最新仓库代码，接口、目录、配置项、事件名及存储方式均为建议而非现有实现描述。新增 revision、单写者约束、成果集成后完成任务等细节是为避免状态不一致而做出的设计选择。尚无实测证据证明 DAG 能提高项目的任务解决率，需通过上述消融实验验证。
