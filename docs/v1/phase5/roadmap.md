# V0.5 开发路线与工作包

顺序执行，前置工作包验收并经用户确认合并后再开始依赖任务。P5-01 可只读审查 core；若需新增接口，先提出单独 core 分支与 ADR，不擅自变更。每个工作包独立本地提交、更新进度及经验，禁止 main 直接开发、未经授权 push/merge/rebase/stash。空仓库仅初始规范文档可作为 main 基线。

## P5-01 基线审查与契约冻结
- 分支：`chore/P5-01-baseline`（web 仓库；P5-01 如仅审查可不提交 core）
- 前置：V0.4 已验收
- 实施范围：读取 core 实际源码、锁定 commit、OpenAPI、事件 schema、真实接口、CLI 与服务测试；识别 artifact、状态、交互、流重试字段缺口；记录兼容矩阵和风险。
- 验收：交付审查报告、真实契约 hash、阻塞清单、性能基线及依赖 PoC 计划；无真实服务则仅允许标记 mock 的实验，不宣称完成集成。

## P5-02 前端工程初始化
- 分支：`feat/P5-02-web-bootstrap`（web 仓库；P5-01 如仅审查可不提交 core）
- 前置：P5-01
- 实施范围：初始化独立 repo、pnpm、React/TS/Vite、路由、主题组件、lint、测试、CI 脚本；选择受支持 LTS 和依赖版本；建立 AGENTS、进度及知识索引。
- 验收：锁文件可复现安装、typecheck/lint/test/build 成功；无核心源码复制，无 token 入包；空态和错误边界可用。

## P5-03 契约客户端与连接安全
- 分支：`feat/P5-03-api-connection`（web 仓库；P5-01 如仅审查可不提交 core）
- 前置：P5-02
- 实施范围：生成 OpenAPI TS 类型、schema validator、REST client、connectionEpoch、内存 token、连接页、Origin 设置指导、统一错误。
- 验收：验证正确/错误 token、回环 URL、服务切换清 cache、拒绝重定向；生成文件 CI 无漂移；真实服务认证读成功。

## P5-04 工作区与会话管理
- 分支：`feat/P5-04-workspace-sessions`（web 仓库；P5-01 如仅审查可不提交 core）
- 前置：P5-03
- 实施范围：实现工作区列表、已授权目录注册、Agent definition、会话创建/详情/分页、导航深链。
- 验收：真实服务创建并读取 session；未经授权目录被拒、跨 workspace 资源不显示；刷新恢复导航并重新认证。

## P5-05 任务与 SSE 基础
- 分支：`feat/P5-05-run-stream`（web 仓库；P5-01 如仅审查可不提交 core）
- 前置：P5-04
- 实施范围：创建 Run 幂等键、流 parser adapter、事件校验、reducer、重连、取消、状态恢复；真实与 mock fixture 分离。
- 验收：重复、缺口、UTF8 分包、410、终态、断线、401、StrictMode 全部测试；创建响应丢失不产生重复 Run；页面关闭服务继续执行。

## P5-06 对话与执行可视化
- 分支：`feat/P5-06-chat-ui`（web 仓库；P5-01 如仅审查可不提交 core）
- 前置：P5-05
- 实施范围：实现聊天布局、历史分页、Markdown、流式文本、工具卡、运行状态、usage、输入法与滚动管理。
- 验收：最终正文不重复；文本、代码、工具失败/截断显示正确；IME、键盘、窄屏、长会话及 XSS 测试。

## P5-07 人工介入与审批
- 分支：`feat/P5-07-interactions`（web 仓库；P5-01 如仅审查可不提交 core）
- 前置：P5-06
- 实施范围：按实际 schema 实现 single/multi/text/approval、提交中状态、重复回答、过期审批与多客户端冲突。
- 验收：拒绝不触发副作用；401/409/超时处理；恢复同 run、重新加载 pending；四种交互通过端到端验证。

## P5-08 代码变更与执行产物
- 分支：`feat/P5-08-diff-artifacts`（web 仓库；P5-01 如仅审查可不提交 core）
- 前置：P5-06
- 实施范围：复用既有 git_diff 输出/授权 artifact，候选 viewer PoC、split/unified、纯文本降级、安全下载；不新增任意路径 API。
- 验收：正常/rename/binary/truncated/恶意 diff fixture；授权下载与失败处理；无数据明确 unavailable；记录可选 core 契约缺口。

## P5-09 任务看板与设置
- 分支：`feat/P5-09-dashboard-settings`（web 仓库；P5-01 如仅审查可不提交 core）
- 前置：P5-07、P5-08
- 实施范围：有限范围任务列表、过滤、会话跳转、有界轮询、连接/主题设置、只读能力展示。
- 验收：不伪造队列位置/进度、不无限 N+1；隐藏页降频、跨连接数据隔离、无权限提升入口。

## P5-10 安全、集成与发布验收
- 分支：`test/P5-10-web-validation`（web 仓库；P5-01 如仅审查可不提交 core）
- 前置：P5-09
- 实施范围：运行全部矩阵、真实 core 联调、构建发布、可访问性、性能、安全头、双仓兼容、CLI 回归、操作指南。
- 验收：所有强制门槛通过，记录 core/web SHA、契约 hash、真实结果与未覆盖范围；等待人工合并，不宣称无测试即验收。

依赖链：01→02→03→04→05→06；06→07、08；07+08→09→10。实际仍建议串行。P5-05 连接与协议测试不得延后到 UI 完成；安全边界从首次接入就生效。
