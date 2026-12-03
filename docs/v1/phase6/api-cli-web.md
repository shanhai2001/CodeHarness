# REST / CLI / Web 集成
保留 V0.4 API 与 V0.5 前端；新增 group API 为草案，以 P6-01 真实契约为准。所有路由沿用本地 Bearer、Host/Origin、workspace grant、幂等和错误结构；不开放远程执行。
| Method / 相对 /api/v1 | 语义 |
|---|---|
| POST /task-groups | workspace_id,goal,role_bindings,client_request_id；202 group handle |
| GET /task-groups | workspace_id,cursor,limit |
| GET /task-groups/{id} | group 状态、active revision、budget、publication |
| GET /task-groups/{id}/plan | 当前计划及 hash |
| GET /task-groups/{id}/tasks | 分页任务与依赖、关联 run IDs |
| POST /task-groups/{id}/plan-revisions | 提交范围内变更提案，重新验证 |
| POST /task-groups/{id}/resume | scope=group 的 interaction_id,answer,client_request_id |
| POST /task-groups/{id}/cancel | 持久化取消 intent，202 |
| POST /task-groups/{id}/publish | 请求生成 SHA 绑定发布审批；非直接合并 |
| GET /task-groups/{id}/events | SSE group 序列重放 |

子 Run 使用原有 /runs/{id}/events、resume、cancel；取消单子任务后的依赖 BLOCKED 由 coordinator 归并。group 级状态 snapshot 与 SSE 重放避免缺口；若 cursor 过期按 V0.4 410 重同步，终态以 REST 为准。OpenAPI 与 group event schema 发布，web 独立生成 TS 类型。没有真实接口不得 mock 成功。建议 CLI：`codeharness tasks start --workspace <id> --goal ...`、`tasks list/show <id>`、`tasks watch <id>`、`tasks cancel <id>`；参数以现有 CLI 实际风格为准。独立 CLI 可在前台持有任务宿主，退出明确停止或保存恢复，不承诺后台继续；服务模式断开仅停止订阅。

## Web 页面
复用三栏工作台；新增 TaskGroup 列表、计划 DAG 只读视图（简单列表/层级图，暂不引入 React Flow）、角色配置选择、任务看板与详情、预算进度、每个 child Run 对话与工具卡、待人工交互列表、集成 Diff 与发布审批。计划审批展示 base SHA、revision、路径重叠风险和预算；任务状态、Run 状态、连接状态分别展示。任务失败需显示阻塞依赖，不用伪造百分比。多 Run SSE 按选中任务订阅，有界连接；group 流负责摘要，不为所有 child 无界开连接。按 connectionEpoch/group_id/run_id 隔离缓存，重复事件去重，未知事件安全降级。Diff 优先复用授权 artifact，不直接读取宿主路径。UI 不能提升并发权限或绕过审批。

## 双仓库交付
核心先在独立分支发布契约与 fixtures，前端在独立分支锁定 core SHA/schema hash，分别测试/提交/人工合并。兼容旧服务时隐藏多 Agent 入口，保留普通聊天。后端未完成不能用假数据标记联调通过。V0.7 再加入可编辑工作流画布。
