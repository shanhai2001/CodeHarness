# CodeHarness 子 Agent 调度设计（精简版）

> 目标版本：V0.6（建议）  
> 建议路径：`docs/design/subagent_design.md`  
> 状态：已实施（V0.6 实验功能，默认关闭）。本版替代此前子 Agent 设计，取消全局写入锁、追加任务、自动快照和自动合并方案。

## 1. 目标与范围

现有 `collaboration` 仅包含未接入运行时的编排原型。第一版目标是让主 Agent 自主创建多个真正运行的子 Agent，并行探索或开发，等待结果、取消任务、检查和集成代码。

参考 Codex 的工具化调度、OpenCode 的父子 Session 机制、Claude Code 的可选 Worktree 隔离。采用单进程 asyncio，复用现有 Runtime，不引入新服务或 Python 第三方依赖；Worktree 功能依赖本机 Git CLI。

| 项目 | 第一版决策 |
|---|---|
| 内置类型 | `explorer`（只读）、`worker`（可写） |
| 工具 | `spawn_agent`、`wait_agent`、`cancel_agent` |
| 调度 | 主 Agent 自主决定，非固定工作流 |
| Manager | 每个主 Run 一个 |
| 并发 / 创建总数 | 每个主 Run 默认 4 / 8 |
| 子任务执行时限 | 默认 300 秒，可复用现有运行时限制 |
| 嵌套 | 一层，禁止子 Agent 再创建子 Agent |
| 模型 | 继承主 Agent 模型及思考强度 |
| 上下文 | 独立历史，不复制父完整会话；不接入长期记忆 |
| 隔离 | `shared` / `worktree`，Explorer 默认 shared，Worker 默认 worktree |
| Worktree 基线 | 当前 HEAD |
| 代码集成 | 主 Agent 使用已有 Git/Shell 工具，按现有权限处理 |
| UI / 监控 | 复用工具卡片、审批通道及现有 Langfuse |

不实现追加任务、恢复任务、Agent 间直接通信、自动重试、递归调度、自定义 Agent、独立模型配置、固定工作流、全局写入锁、自动快照、自动 stash、自动提交、自动合并、自动 push、专用 Git 管理页面。以上不是预留接口的要求，按实际需求再扩展。

## 2. 架构与代码组织

```mermaid
flowchart TD
    UI[Web / CLI] --> Main[主 Agent Runtime]
    Main --> TE[ToolExecutor]
    TE --> M[Run 级 SubagentManager]
    M --> E[Explorer 子 Run]
    M --> A[Worker A 子 Run]
    M --> B[Worker B 子 Run]
    E --> S[共享 Workspace / 只读]
    A --> WA[独立 Worktree A]
    B --> WB[独立 Worktree B]
    WA --> G[Git CLI]
    WB --> G
    M --> R[现有 Run Store / 事件 / 审批]
```

主、子 Agent 复用相同的 Agent Loop 实现，但每次创建独立的运行上下文、ToolExecutor 执行上下文、消息历史、取消状态及 Run ID。Manager 不负责任务规划，不实现第二套推理循环。

建议在现有模块上增量修改：

```text
src/codeharness/
├── collaboration/
│   ├── __init__.py
│   ├── manager.py       # 创建、等待、取消、退出清理
│   └── tools.py         # 工具 Schema 与注册
├── workspace/
│   ├── builtin_tools.py
│   └── worktree.py      # Git 工作目录创建、检查、安全清理
├── api/agent_runs.py
└── cli/runtime.py
```

文件名为建议，不强制重构现有目录。旧 `CollaborationOrchestrator` 暂不接入新路径，保留现有测试；确认无调用者后再决定是否移除。Web 和 CLI 优先复用同一工具注册和 Runtime 构建入口。

## 3. Agent 类型与工具契约

### 3.1 两种内置类型

| 能力 | Explorer | Worker |
|---|---|---|
| read_file / list_files / grep | 按父权限允许 | 按父权限允许 |
| write_file / edit_file | 禁止 | 按父权限允许 |
| run_shell | 禁止 | 按父权限及审批允许 |
| MCP | 默认禁止 | 按父权限；必须满足工作目录约束 |
| load_skill | 按权限，不能借此扩大工具权限 | 按权限 |
| spawn / wait / cancel 子 Agent 工具 | 不注册 | 不注册 |
| 默认工作目录 | 父工作目录 | 独立 Worktree |

角色只需使用简单配置和提示词，不需要为每种角色创建新的 Python 子类。权限必须由 ToolExecutor 强制执行，不能只依赖提示词。`read_tool_result` 仅能访问当前子 Run 有权读取的结果。

### 3.2 spawn_agent

```json
{"agent_type":"worker","task":"实现 MCP 管理 API，仅修改后端相关文件，运行测试并返回摘要。","isolation":"worktree"}
```

`agent_type`、`task` 必填；`isolation` 可省略，由角色默认值确定。角色与隔离方式独立。Worker 显式选择 shared 时，只适合明确不重叠的任务或串行开发；第一版不提供共享目录写入冲突的强保证。非 Git 项目不自动降级为可写共享模式。

```json
{"agent_id":"run_102","status":"pending","isolation":"worktree"}
```

成功注册后立即返回，不等待任务执行完毕。Worktree 创建可以在子任务内进行，失败需进入终态并返回原因。`agent_id` 直接复用子 Run ID。状态名称适配现有 Run 枚举，下文为语义示例。

### 3.3 wait_agent

```json
{"agent_ids":["run_102","run_103"],"timeout_ms":60000}
```

等待所有指定子任务进入终态，或到达等待超时。超时时返回当前状态，不取消子任务；重复等待已结束任务直接返回已保存结果。

```json
{
  "timed_out":false,
  "agents":[{
    "agent_id":"run_102",
    "status":"completed",
    "result":"已实现接口，12 项单元测试通过。",
    "worktree_path":"/path/to/worktree",
    "branch":"codeharness/run_100/run_102",
    "base_commit":"e4f8a12",
    "changed_files":["src/api/mcp.py","tests/test_mcp.py"]
  }]
}
```

返回结果应有长度上限，复用现有大工具结果存储能力。文件列表由 Git 状态及相对基线的提交差异获取，不仅依赖模型自述；测试结果由子 Agent 报告，主 Agent 应独立验证必要测试。失败或取消也应返回已知 Worktree 与变更信息。已清理的 Worktree 不应被表示为仍可访问。

### 3.4 cancel_agent

```json
{"agent_id":"run_102"}
```

请求取消，等待实际执行停止后才标记为已取消；重复取消终态任务返回现有状态。禁止取消、等待或读取非当前父 Run 所属子任务。无效 ID、数量超限、隔离创建失败等复用现有结构化错误类型。

### 3.5 工具调度提示词

- 将可独立完成的任务委派给子 Agent，不为简单任务无意义地派生。
- 明确任务目标、背景、文件范围、依赖和验收条件。
- 并行 Worker 优先使用独立 Worktree，并尽量减少修改范围重叠。
- 不重复正在委派的工作；依赖前序变更的任务应先完成集成。
- 子 Agent 结束后检查变更及测试结果；未集成的变更不能宣称已经修改主项目。

## 4. Runtime、权限与生命周期

### 4.1 运行上下文

子 Agent 使用基础系统提示词、角色提示词、适用的 AGENTS.md、任务描述和可用工具信息。继承模型、思考强度、授权范围，不复制父完整消息历史。使用现有上下文窗口管理和压缩能力，不启用长期记忆检索或写入。可共享线程安全或异步并发安全的模型客户端及只读配置，不共享可变历史或工具执行状态。

### 4.2 调度管理

Manager 由主 Run 持有，维护子 Run ID 到 asyncio Task 及结果的映射、创建总数、并发信号量。建议接口 `spawn / wait / cancel / close`。子任务执行使用现有 Runtime factory，不在 Manager 中构造第二套 Agent Loop。

默认并发 4、总创建 8（失败及重建计数）、执行时限 300 秒（从开始执行计，排队时间仍受父 Run 生命周期约束）。优先使用现有全局模型/运行资源限制；这些每 Run 限额不是全服务并发上限。第一版不新增复杂的 Token Budget 或分布式限流系统。

使用 `asyncio.wait` 或等价不取消底层任务的等待实现；避免直接以会传播取消的 `wait_for(gather(...))` 实现等待超时。注册、计数、关闭应防止并发竞争，创建后保留强引用。复用现有 Run 状态，不另建 SubagentStatus 枚举。

### 4.3 权限与审批

有效权限 = 系统限制 ∩ 父 Run 有效权限 ∩ 角色限制；Worktree 路径映射只是执行目录调整，不代表新增授权。Explorer 使用真实只读白名单。Worker 的写入、Shell 和 MCP 按原权限与审批规则执行；无法确认会遵循 Worktree 边界的 MCP 工具不得在隔离 Worker 中开放。禁止通过 Skills 或工具结果间接提升权限。

审批事件携带父 Run ID、实际子 Run ID、工作目录和具体操作，复用现有用户审批入口。不得把父 Run 的单次批准自动扩展为子 Run 的任意操作。审批等待、取消、超时必须能互相正确处理。

### 4.4 生命周期

```mermaid
flowchart TD
    S[创建子 Run] --> Q[排队]
    Q --> R[执行 / 按需审批]
    R --> C[成功]
    R --> F[失败或超时]
    Q --> X[取消]
    R --> X
    C --> K[记录结果并释放 Runtime]
    F --> K
    X --> K
    K --> W[检查 Worktree: 无变更才自动清理]
```

子 Agent 为单次任务。结束后释放活动 Runtime，保留历史和必要 Worktree，不支持追加、恢复或接管。

主 Run 结束、失败、取消时，在 finally 中停止并等待未结束子任务、审批和相关子进程清理；正常结束前主 Agent 应先等待需要的结果，否则剩余任务也应被取消。确保 Shell 子进程退出后再清理 Worktree；无法确认停止时保留目录并报告异常。不得留下无主后台任务。服务重启复用现有 Run 中断处理，未完成任务标记中断，不自动恢复；有修改或状态不明的 Worktree 保留。

## 5. Git Worktree 设计

### 5.1 创建与绑定

Worktree 是通用 Workspace 能力，不与 Agent 生命周期强绑定。`workspace/worktree.py` 提供轻量的创建、状态检查和安全删除接口，不负责自动提交或集成。

建议位置：`~/.codeharness/worktrees/<parent_run_id>/<child_run_id>/`，分支名使用系统生成的安全唯一标识。例如：

```bash
git -C "$PARENT_WORKSPACE" worktree add -b "codeharness/$PARENT_RUN_ID/$CHILD_RUN_ID" "$WORKTREE_PATH" "$BASE_COMMIT"
```

创建前验证 Git 可用、仓库存在、HEAD 可解析、无未解决合并冲突，记录仓库根目录和当前 HEAD SHA。使用参数数组启动 Git，不拼接未校验的 Shell 字符串。路径应位于受管理根目录中，不覆盖现有文件夹或其他分支；若父 Workspace 是仓库子目录，映射相同的相对子目录并维持原授权范围，不扩大到整个仓库。

所有 workspace 工具、Shell cwd、项目配置发现和上下文检索均使用对应子工作目录，而不是继续引用父目录。不要以进程级 `os.chdir` 或全局环境变量切换目录。Git Worktree 共享对象库和部分仓库元数据，并不是安全沙箱；Shell 若没有真正路径沙箱，仍可能访问其他目录，必须遵循现有权限和审批，并向用户明确隔离范围。

### 5.2 父目录存在未提交变更

第一版基于当前 HEAD，不包含 staged、unstaged 或 untracked 内容。创建前检查父目录状态，向主 Agent 返回警告；若任务依赖未提交内容，应由主 Agent 自行完成、等待依赖集成或明确选择合适的 shared 模式，不能假设 Worker 已获得这些内容。

不自动 stash、commit、reset、复制用户文件，也不创建内部快照。不自动 git init；无 Git、无 HEAD、非 Git 项目时 Worktree 创建失败应明确返回，Explorer 仍可运行；可写共享模式只能显式选择。

被忽略文件、依赖环境及本地配置通常不会随 Worktree 创建自动复制。第一版由 Worker 按现有权限进行必要初始化，禁止自动复制密钥和忽略文件。Worktree 基于当前 HEAD 的限制也适用于主 Agent 刚集成但未提交的修改。

### 5.3 代码交接与集成

Worker 不需要运行时强制提交。完成后返回目录、分支、基线 SHA、变更文件和结果；如果没有改动且目录已清理，则返回清理状态。存在改动时保留原始文件，包括未跟踪文件。

主 Agent 使用已有工具检查 Worktree 差异，并串行集成至主工作目录。可根据实际情况采用精确编辑、经过审查的补丁或已获授权的 Git cherry-pick 等方式，不强制某种 Git 命令。未提交变更无法直接 cherry-pick；`git diff HEAD` 也不包含未跟踪文件，应单独检查和处理。集成前检查父目录现有修改和暂存区，不覆盖用户已有内容；发生冲突时停止当前集成并报告，由主 Agent 在权限范围内解决或向用户询问。

不提供 `merge_agent`，不自动提交或合并，不自动 push。已有 Shell 工具如果被禁用或权限不足，主 Agent 必须报告保留目录及尚未集成的状态，不能绕过审批；第一版不承诺这种配置下的自动集成。

Worktree 能隔离并行修改，但无法消除最终语义冲突；主 Agent 应检查变更、依赖兼容性并运行集成测试。共享模式不提供并行写入保护，任务范围约束只是协作约定。

### 5.4 清理规则

| 情况 | 处理 |
|---|---|
| 无 staged/unstaged/untracked 修改，且 HEAD 仍为创建基线，无额外需保留文件 | 确认运行停止后安全删除 |
| 存在任意修改、未跟踪文件、新提交或状态不明 | 保留并报告目录 |
| 失败或取消 | 同样检查状态，不按执行结果决定是否删除 |
| 已集成 | 主 Agent 或用户核验后，通过现有工具明确清理；第一版不自动推断已集成 |
| Git 删除失败 | 保留并记录原因，不强制删除 |

检查应包含 staged/unstaged、untracked、需要保护的 ignored 文件和 HEAD 变化；不能仅凭 `git status` 默认输出判断无修改。仅操作系统自己创建的 Worktree/分支；不使用 `--force` 或 `git branch -D` 自动清理，不清理用户已有的其他 Worktree。安全删除后可使用 Git 非强制分支删除；无法安全删除则保留分支并记录。服务退出或重启不批量删除残留目录。

## 6. 数据持久化与界面

优先复用 Run 和 Session 表。最小新增字段建议为 `parent_run_id`（可空，索引）和 `agent_type`（主 Run 默认 main）；任务输入、运行状态、结果、耗时复用现有字段。隔离模式、Worktree 路径、分支、基线 SHA、保留/清理信息复用现有 Run metadata 或结果存储；如确无扩展字段，再做最小迁移。实际表名与字段类型以仓库为准。

如 Run 必须绑定 Session，建立内部子 Session，具有独立消息历史及父关联，不进入普通会话列表。不要新增 Agent、任务组、依赖关系等专用表。持久化记录不代表活跃任务可恢复。

Web 和 CLI 使用现有事件通道，事件携带父、子 Run ID；聊天卡片显示角色、任务、状态、耗时、结果，Worker 额外显示隔离方式、保留目录和变更摘要。异步 spawn 返回只是启动状态，完成事件应更新对应卡片。审批复用现有入口；第一版不新增独立子 Agent 详情页或 Worktree 管理页面。设置仅增加启用开关，默认关闭或沿用项目的实验功能发布策略，关闭后不注册调度工具。

复用现有 MLflow Trace 上下文；子 Run 的模型与工具仍走统一追踪入口，不新增监控平台。子 Agent 专用父子 Span 尚未单独验收，不作为本次上线门槛。

## 7. 开发计划

### 阶段一：核心运行闭环

- 核验 Runtime factory、Session/Run、ToolExecutor、审批与事件接口。
- 实现两种角色、Run 级 Manager、三个调度工具及独立上下文。
- 实现并发、总数、时限、归属校验、取消传播和只读权限。
- 使用测试模型或受控环境验证两个 Explorer 并行运行、等待及取消。

### 阶段二：Worktree 与 Worker

- 实现 Git 检查、创建、工作目录绑定、变更摘要及安全清理。
- 接入 Worker 权限和审批，核验 Shell/MCP 是否遵守工作目录限制。
- 完成两 Worker 并行修改、代码交接、脏目录提醒和冲突场景测试。
- 扩展父子 Run 持久化及必要的 Worktree 元数据。

### 阶段三：Web / CLI 接入与验收

- 共用 Runtime 构建和工具注册入口，增加启用开关。
- 复用工具卡片、事件、审批、Langfuse；完成端到端测试。
- 安全测试通过后再对用户开放可写子 Agent。

## 8. 验收标准

| 场景 | 通过条件 |
|---|---|
| 自主调度 | 主 Agent 能通过工具创建两个子任务并获得结果，不依赖手工调用 Manager |
| 并行 | 两个子任务执行时间实际重叠；并发及总数超限被限制 |
| 上下文 | 子 Agent 历史、工具结果、短期上下文互不污染 |
| 权限 | Explorer 写入、Shell、未授权 MCP 被拒绝；Worker 不越权；审批关联正确 |
| 归属及嵌套 | 不允许跨父 Run 等待/取消，不允许创建孙 Agent |
| 等待超时 | 返回当前状态，仍可再次等待正常运行的子任务 |
| 取消 | 排队、运行、审批、Shell 执行中均能正确终止或报告未能终止；父退出无孤儿任务 |
| 隔离 | 两个 Worker 可修改同名文件且不直接覆盖对方或主目录；所有工具使用正确目录 |
| 变更交接 | 返回真实目录、基线及修改摘要；主 Agent 可按权限检查和集成；没有自动提交或 push |
| 脏目录 | 创建 Worktree 不改变父 HEAD、暂存区或文件内容，明确提示未提交内容不可见 |
| 合并冲突 | 不静默覆盖用户或其他 Worker 修改，保留原始变更并报告 |
| 清理 | 无变更且安全的目录可删除；未跟踪文件、新提交、失败/取消的有修改目录得到保留 |
| 非 Git / Git 失败 | 返回明确错误，不自动 init 或降级写入，不遗留未记录的目录 |
| 重启 | 中断状态正确，保留存在变更或状态不明的 Worktree |
| 产品接入 | Web 和 CLI 都能真实调度；状态、结果及审批准确展示，现有功能测试通过 |

端到端示例：主 Agent 委派两个 Worker 分别开发 MCP 后端和前端，各自在 Worktree 中完成；主 Agent 等待、检查并集成变更，运行必要测试，向用户说明最终状态。任务结束后无活动子 Runtime，未集成变更仍可找回。

## 9. 实施结果（2026-12-08）

阶段一至阶段三已完成，实际代码入口如下：

- `collaboration/manager.py`：Run 级 Manager、并发/总数/超时、等待、取消、审批请求与生命周期事件。
- `collaboration/runner.py`：复用 `AgentServiceV2` 创建隐藏子 Session/Run，绑定 Worktree 并持久化结果。
- `collaboration/runtime.py`：Web/CLI 共用的 Manager 与子 Runtime 构建入口。
- `collaboration/tools.py`：`spawn_agent`、`wait_agent`、`cancel_agent`。
- `workspace/worktree.py`：Git 仓库检查、Worktree 创建、状态检查和保守清理。
- `agent/nodes.py`、`agent/graph.py`、`agent/service_v2.py`：父 LangGraph 审批桥接。
- `api/agent_runs.py`、`cli/runtime.py`：真实产品接入、事件转发和功能开关。
- `web/src/hooks/useAgentConversation.ts`、`web/src/components/ProcessPanel.tsx`：子 Agent 过程展示。

子 Agent 卡片包含角色、任务、状态、耗时和结果；Worker 另含隔离方式、变更文件、
保留目录、分支和警告。实时事件与历史过程使用同一组字段。

设置页的启用开关持久化在 `subagent_settings` 表。没有设置行时沿用
`CODEHARNESS_SUBAGENTS__ENABLED`；用户保存后数据库值优先。关闭后下一轮运行不注册
调度工具，正在运行的父 Run 不受影响。

验证结果：后端全量 `533 collected, 530 passed, 1 skipped, 2 failed`（关闭嵌入式
可观测性并在沙箱外执行进程检查），两项失败均为既有 `tiktoken` 环境断言；前端
`type-check`、`lint` 和生产构建通过。已覆盖两个
Explorer 并行、真实 Worker Worktree 写入、同文件并行、父目录脏状态、非 Git、
冲突、未跟踪/ignored/新提交保留、服务重开后未完成任务显示执行状态未知且不自动
恢复并保留有修改的 Worktree、审批恢复、执行超时（包括子 Runtime 吞掉取消
的情况）、取消、孤儿进程、CLI 每 Run 作用域重置、设置 API 和历史过程过滤。
Web 与 CLI 产品级测试均通过真实父 Runtime 创建两个 Explorer、等待结果并返回父回答。

限制：

- shared Worker 不提供并行写冲突保护，只适合不重叠或串行任务。
- Worktree 是修改隔离手段，不是安全沙箱；Shell 仍按审批和现有权限运行。
- 隔离 Worker 不开放 MCP；shared Worker 的 MCP 目录约束取决于具体 Server。
- 已使用真实模型完成两个 Explorer 的浏览器调度、结果展示与历史恢复验收；未使用真实供应商模型完成双 Worker 端到端开发和集成。
- 没有子 Agent 独立详情页、Worktree 管理页、追加任务或自动合并。

参考入口（用于设计溯源，不是兼容性承诺）：[Codex 源码](https://github.com/openai/codex)、[Claude Code 子 Agent 文档](https://code.claude.com/docs/en/sub-agents)、[OpenCode Agent 文档](https://opencode.ai/docs/agents/)、[Git worktree 手册](https://git-scm.com/docs/git-worktree)。
