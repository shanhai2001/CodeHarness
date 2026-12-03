# AskUser、权限审批、代码 Diff 与产物

## 人工介入
只渲染服务端 pending_interaction 与真实 answer_schema。single 用 radio，multi 用 checkbox 并验证 min/max，text 使用长度约束，approval 独立展示操作摘要、目标路径/命令、权限范围、风险与明确批准/拒绝按钮（不得默认批准）。无法理解 schema 时关闭提交并提示 CLI 处理；不把用户需求选择等同安全审批。

提交前查询当前 Run 与 interaction 是否仍有效；服务器仍须原子验证 interaction_id、审批摘要/版本与权限。请求 POST resume 使用 client_request_id；提交期间禁重复点击，保留原回答；202 仅代表已接受，界面等待 resolved 或权威快照。其他客户端已经回答时显示冲突，刷新，不重放新答案。未知结果可用同 ID 核对；过期/能力快照改变需新交互。多浏览器同时提交由服务器裁决。拒绝审批不触发工具；无法确认审批状态时不得以本地 UI 推断已批准。

## Diff 数据边界
V0.4 已有 git_diff 工具及可选 artifact 下载，不承诺存在任意路径或实时 diff 查询 API。V0.5 首选展示当前 Run 已记录、授权的 unified diff 工具结果或 artifact。必须标记来源、run、生成时间、是否截断；称为历史快照而非当前工作树。无 diff 时展示“暂无变更数据”，不自动发起 Shell 或 git_diff；用户可通过正常 Agent 任务请求检查变更。

采用成熟 diff parser/viewer 候选 react-diff-view + parseDiff（PoC 验证）或纯文本安全降级。支持 unified/split、文件列表、hunk、行号、添加/删除标识、复制；rename/binary/empty/truncated 给独立提示。不提供在线修改、应用 patch、丢弃改动、提交 Git 或任意文件读取。所有路径视为显示文本，不做本地文件链接。

若真实 V0.4 缺少安全产物下载且 Diff 需求无法满足，P5-01 提出独立 core 工作包（经用户批准），仅补齐 V0.4 已规划的授权 artifact 路由或标准事件字段，需 workspace/run 授权、路径边界、大小限制、契约与 CLI 回归。未批准则保留已有结果展示及明确不可用；不自造后端端点。

## 产物和工具结果
GET artifact ID 使用认证 fetch；检查响应类型与大小，默认附件下载，文件名清洗、临时 object URL 使用后 revoke。禁止内联 HTML/SVG/脚本、外部图片自动加载、任意 file:// 或 javascript: 链接。大文本流式有限读取或仅下载；二进制只标记类型和大小。工具输出与日志按不可信文本展示，不能成为新的浏览器指令。
