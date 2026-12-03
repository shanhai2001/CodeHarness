# Git Worktree 与分支隔离
Git Worktree 共享对象库和部分 refs，但各自有工作目录和 index，不是安全沙箱。复用 git CLI 参数数组与 porcelain -z，不拼接 Shell。P6-01 确认 Git 版本和现有 Workspace backend；V0.6 仅支持本地有稳定 commit 的 Git 仓库，非 Git 项目保留普通单 Agent 模式。

## 路径及所有权
默认 `~/.codeharness/worktrees/<repo-id>/<group-id>/<task-id>-<attempt>/`，用户可配置可信根；不在业务项目内制造嵌套目录，不要求复制整个仓库。repo-id 来自 canonical common dir 与 workspace grant；路径和分支名由服务生成，禁止模型提供任意路径。检查符号链接、路径逃逸、已有目录/分支、磁盘空间、原工作区 dirty 状态。原仓库未提交修改不自动带入任务，也不自动 stash；向用户展示将使用的 base SHA，不明确时停止。初始 integration branch `ch/task/<group-id>/integration`；子任务 `ch/task/<group-id>/<task-id>-a<attempt>`。这些是产品生成分支，与开发 CodeHarness 本身的 feat/P6 分支不同。

## 创建及恢复
先登记资源 intent（PREPARED），再在 repo metadata lock 下调用受控 git worktree add（指定新 branch、明确 SHA、目标路径）；核对 worktree list --porcelain -z、HEAD、branch、common dir，成功后标 READY。外部 Git 操作不可与 SQLite 原子提交；崩溃后检查 refs/path/HEAD 与 intent，匹配才接管，冲突标 UNKNOWN 并等待人工核对，不盲目重试。每个写任务独占 worktree，重试新分支或经验证原分支；无任意 checkout/rebase/reset --hard/clean。Git hooks、filter、submodule、外部 diff、credential helper 等可能执行外部代码，需可信仓库配置检查与受控环境；禁止自动拉取网络或执行未知 hook。必要的 Git 操作走专用服务白名单，不向模型暴露 git 元数据写权限。

依赖任务在前置结果已集成后从当前已确认 integration SHA 创建；独立任务可共享初始 SHA。任务工作区必须读取相同用户授权的项目规范；文件路径工具绑定该 worktree，不能借相对路径、绝对路径、symlink 或 .git 引用越界。宿主 trusted shell 能突破应用路径边界，因此无真实沙箱时默认不允许同一 repo 多个具有任意 shell 权限的 Agent 并行；可在显式风险确认下串行测试，或待验证沙箱后并行。外部进程不可被租约真正 fencing。

## 清理
任务完成保留 branch、commit、日志与证据。仅清理服务创建、归属核验且干净、无活动 Run 的 worktree，默认用户确认；不 force remove，不自动 prune 用户目录，不自动删 branch。启动列出 orphan intent 与 orphan worktree，人工选择恢复或清理。可设置磁盘配额告警；不清除未验收成果。原用户工作区、main 与远端默认不动。
