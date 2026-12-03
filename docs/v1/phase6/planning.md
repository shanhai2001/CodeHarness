# 自动任务拆分与重规划
## 流程
需求分析 Agent 收集目标、约束、验收、变更范围；不足时复用 AskUser 的单选、多选、文本。Planner 只读仓库，先读取实际模块、测试、依赖、AGENTS 与既有经验，再输出结构化计划；不凭模型猜测直接并行修改。独立 Reviewer 评估计划的完整性、依赖、可测试性及共享文件风险。用户首次确认计划后才创建写 Worktree。

```json
{"revision":1,"base_sha":"<verified sha>","goal":"修复登录及补充测试","tasks":[{"key":"auth","goal":"修复认证逻辑","role":"developer","depends_on":[],"write_paths":["src/auth.py"],"read_paths":["src/"],"acceptance":["认证回归通过"],"test_commands":[["pytest","tests/test_auth.py"]],"estimated_tokens":12000},{"key":"tests","goal":"补齐回归测试","role":"developer","depends_on":["auth"],"write_paths":["tests/test_auth.py"],"acceptance":["覆盖过期 token"]}]}
```
字段为候选 schema；实际模型适配使用 Pydantic structured output 或 JSON 校验，禁止直接执行模型输出命令。key 仅局部标识，服务分配稳定 ID。每项必须有可观察验收和输入基线；估算缺失使用保守上限。

## 确定性校验
校验 unique key、依赖存在、无自环、拓扑排序 O(V+E)、任务数/深度/预算、规范化路径、授权范围、角色允许列表；检测目录祖先重叠、共享构建/锁文件、接口修改、数据库迁移及外部副作用。重叠写集不得同时启动；无法判断语义冲突时保守串行。依赖项须已成功集成，不能仅以开发 Run COMPLETED 为依赖满足。Plan 校验失败给结构化错误，最多两次模型修正；仍失败询问用户。禁止任意递归派生子 Agent。

## 人工评审与变更
计划视图展示 DAG、预期文件、依赖、风险、预算和验收；审批绑定 revision hash、base SHA、角色及权限配置。用户修改导致新 revision，旧审批失效。默认所有写计划需确认；用户可明确授权同范围自动重规划策略（非默认）。已运行/已集成任务不可原地改写；重规划仅替换未开始任务或新增修复任务，保留历史 revision、artifact 和依赖映射。跨范围、权限扩大、预算扩大或高风险变更必须重新确认。重规划最多 2 次，单任务重试默认 1 次，超过限额进入待人工处理。禁止失败无限循环。

## 准确性评估
冻结至少 20 个任务样本（单模块、跨模块、共享接口、迁移、测试失败、模糊需求），人工标注必需依赖与验收。指标：遗漏关键约束、依赖召回、可执行任务比例、人工修正率、最终真实测试通过率、返工成本；不能把 DAG 合法等同于拆分正确。对比单 Agent、串行多 Agent、并行多 Agent，报告 token 与耗时。计划不可靠时退回单 Agent 或串行，不阻塞基础能力。
