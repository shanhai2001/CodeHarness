# 前端组件与 UI 设计系统

shadcn/ui + Tailwind CSS 优先，使用语义化 CSS variables；不依赖外部 CDN。建议默认中性色、蓝色交互重点，成功/警告/失败同时有文字与图标。字号 14px 正文、12px 辅助、16–20px 标题，代码等宽字体；4px spacing 基准，8px 圆角，保证实际对比度。深色、浅色均需验收，具体视觉仍可在 P5-02 与用户确认。

| 组件 | 输入 | 输出/职责 |
|---|---|---|
| AppShell | 当前路由、连接状态 | 左栏、主区、详情栏与焦点管理 |
| ConnectionForm | 本机 URL、token | connect/disconnect 意图，不持久化 secret |
| WorkspacePicker | WorkspaceView[] | select/register 意图 |
| SessionList | Page<SessionView> | 分页、选择、创建 |
| ChatTimeline | MessageView + projection | 历史和增量合成，不直接 fetch |
| MessageBubble | role、content、status | 安全 Markdown/复制 |
| ToolCard | tool projection | 展开、失败、截断、产物引用 |
| Composer | draft、activeRun | submit/cancel；IME guard |
| InteractionCard | pending + schema | answer intent；批准独立按钮 |
| RunInspector | RunView/projection | 状态、usage、事件详情 |
| DiffViewer | 已授权 diff snapshot | 只读 split/unified、文本降级 |
| RunDashboard | 已加载 runs | 过滤、跳转、覆盖范围 |
| SettingsPanel | 非敏感偏好、能力 | 更新本地偏好、只读后端配置 |
| ErrorBoundary / ErrorPanel | 规范化错误 | 重试读、复制脱敏 ID、恢复建议 |

不以 UI 禁用替代服务授权。组件 props 使用后端 DTO 或显式 view model，不透传 ORM 或私有状态。共享 UI 不依赖业务 feature。列表使用稳定 ID，空态、loading、error、partial、disconnected 都有独立处理。布局与主题可持久化，消息、工具结果、token 不持久化浏览器。真实状态不可由设计样例填充；开发 mock 明确水印且生产禁止自动启用。
