# 代码集成、审查与发布
1. Developer 完成后以真实 Git status/diff 验证 write_paths、敏感文件、未跟踪文件和测试证据。只暂存本任务批准的路径，服务可在明确授权的任务分支创建本地提交；不得提交无关修改或自动推送。记录 base/head SHA 与 artifact。
2. Integration Manager 单 repo 串行，在专用 integration worktree 将已验收候选 commit 按依赖拓扑和稳定 ID 顺序集成。推荐受控 cherry-pick（仅服务生成、非 merge 的已验证 commit），基线 PoC 比较 merge；不在原项目 main 操作。独立任务从较旧 SHA 产生时检查 actual diff 与已集成路径；冲突停止，保存证据及原 SHA，禁止自动选 ours/theirs。恢复前核对 CHERRY_PICK_HEAD/HEAD/index；不能确定则 UNKNOWN，绝不盲目继续。冲突修复可创建新的明确任务与 Worktree，重新审查；不擅自丢弃原结果。
3. 每次集成后运行必要回归（受控 Test Runner），记录命令、环境摘要、退出码、日志、被测 SHA。失败时阻止依赖启动，标明失败的 integration SHA；保留证据，后续修复通过新 commit，不自动 reset。Task SUCCEEDED 需候选实际已集成且任务验收通过。
4. 所有任务完成后独立 Reviewer 对固定 integration SHA 审查需求覆盖、接口、风险、测试；最终全量测试与安全检查。评审仅建议，发布由用户决定。任何新 commit 使旧 review/test 与发布审批失效。
5. 默认交付 integration branch、SHA、Diff、测试、未解决事项；不自动合并 main。用户显式批准发布时绑定 repo、目标 main 原 SHA、候选 SHA、测试证据 hash、策略 revision；在 repo lock 内重新核对 main、工作区状态和 fast-forward 条件。建议 V0.6 只支持干净、可快进的本地发布；main 在原工作区 checkout 时由人工执行或在明确授权且干净的原工作区进行受控 fast-forward，禁止直接 update-ref 造成工作树不同步。main 已前进则 STALE，重新集成/测试/审批；非快进、冲突、远端推送交给用户。审批不是执行完成，必须核对真实 SHA 后才写 PUBLISHED。

## 失败与回滚边界
未发布时 main 没有改变，不需要回滚主分支。集成失败保留工作区与提交，允许用户取消、修复或导出 patch。已经发布后不自动 reset/revert；回退是独立批准任务。任何未知 Git 副作用先对账。测试失败不允许标记任务已验收。
