# 子 Agent Worktree、审批与异步 Shell 清理

## 异步 Shell 取消不能只等待父进程

**现象**：取消 `run_shell` 后，`process.wait()` 很快返回，但后台子进程仍存活并占用输出管道。

**根因**：父 Shell 已退出时 `process.returncode` 已被设置；若在终止函数开头提前返回，
就不会清理同一进程组中忽略 `SIGTERM` 的子进程。

**方案**：使用 `asyncio.create_subprocess_shell(..., start_new_session=True)`；取消或超时时
无论父进程是否已退出，都对进程组发送 `SIGTERM`，等待 3 秒后再发送 `SIGKILL`。

**验证**：构造父 Shell 立即退出、子进程忽略 `SIGTERM` 的命令；取消后断言任务在 6 秒内
结束，并确认子进程已退出或成为僵尸，不再继续运行。

## Worktree 只清理确定无变更的目录

**做法**：创建时记录当前 HEAD，结束后检查 staged、unstaged、untracked、ignored、
冲突和 HEAD 变化。只有完全干净且 HEAD 未变时才使用 Git 非强制命令移除；
存在修改、新提交或状态不可确认时保留目录和分支并返回警告。

**边界**：Worktree 不包含父目录未提交内容；它隔离修改，但不是安全沙箱。

## 父图审批桥接

子 Worker 的审批不能自行阻塞成不可见任务。Manager 保存待审批 Future，父图在
`wait_agent` 前通过现有 `interrupt` 向用户提问，再把决定解析回对应子 Run。
等待、超时和关闭都必须清理悬空审批，避免父 Run 结束后留下无主任务。

## 测试替身与图构建

旧测试使用 `Mock(spec=ToolExecutor)`，而实例属性 `permission_mode` 不在 Mock 的
spec 中。图构建读取该值时应回退到 `PermissionMode.READ_ONLY`，避免测试替身触发
`AttributeError`，同时保持真实执行器的权限过滤不变。

## 子 Runtime 吞掉取消时仍需识别超时

**现象**：Manager 的 `asyncio.timeout` 到期后，子任务可能被记为 `CANCELLED` 而不是
`FAILED`，用户看不到超时原因。

**根因**：`PersistedSubagentRunner` 会捕获 `CancelledError` 并完成 Worktree 检查后
返回取消结果。异常不再从 `timeout` 块传播，上下文管理器因此不会抛出 `TimeoutError`。

**方案**：保留 `asyncio.timeout` 返回值，在 `async with` 正常退出后检查
`timeout.expired()`；一旦到期，显式抛 `TimeoutError`，由 Manager 统一记录失败原因。

## 子事件应持久化但不进入父过程时间线

子 Run 的模型和工具事件带有 `agent_id`。前端实时流已按该字段过滤，但历史过程仍由
后端从已存事件重建，因此 `build_process_steps` 和 `build_partial_answer` 也要跳过
非 `subagent.*` 的子事件，否则父回答会混入子输出，取消时还可能把子输出当成父的部分回答。

## CLI 调度器必须按主 Run 重置

CLI Runtime 跨多轮对话复用，如果不重置 Manager，创建总数会跨 Run 累计，并且旧 Run 的
子任务 ID 仍可被查询。每次 `create_run` 应调用 `reset(parent)`，关闭残留任务、清空
记录和审批、恢复创建计数并更换父 Run 上下文。
