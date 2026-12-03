# V0.5 技术选择与取舍（建议决策，P5-01 确认）

| ID | 采用/优先验证 | 备选 | 理由与代价 / 重评条件 |
|---|---|---|---|
| WEB-01 | React + TS + Vite SPA | Next.js / Vue | 继承既定栈；本地工具无需 SSR，路由 fallback 需配置；远程 SEO 需求再评估 |
| WEB-02 | pnpm | npm / yarn | 锁定依赖、安装一致；新增包管理工具；团队无法使用则复核 |
| WEB-03 | shadcn/ui + Tailwind CSS | Ant Design / MUI | 源码可控、适合定制工作台；自行维护组件及可访问性；复杂表格需求再评估 |
| WEB-04 | React Router | TanStack Router | 常规 SPA 路由、低学习成本；类型化路由需求再评估 |
| WEB-05 | TanStack Query + useReducer | Redux Toolkit / Zustand | 区分 server state 与流投影；大规模跨页面状态复杂后再加 store |
| WEB-06 | openapi-typescript + openapi-fetch | Orval / 手写 SDK | 复用后端契约、少量代码；运行时还需 schema 校验 |
| WEB-07 | fetch + eventsource-parser | EventSource / WebSocket | Bearer header 与既有 SSE；重连/背压自己协调；双向高频通信才评估 WS |
| WEB-08 | react-markdown + remark-gfm | 自研渲染 / HTML | 复用 Markdown、安全默认文本；仍需链接过滤与 XSS 测试 |
| WEB-09 | react-diff-view 候选 | Monaco Diff / 纯文本 | 只读 unified diff 不需 IDE；复杂编辑需求再评估；PoC 不过则文本降级 |
| WEB-10 | Vitest + Testing Library + MSW + Playwright | Jest / Cypress | 单元、契约 mock、真实浏览器分工；测试成本需控制 |
| WEB-11 | 内存 token、精确 loopback Origin | 持久 token / cookie / OAuth | 降低泄漏与 CSRF；刷新需重新输入；远程身份另立 ADR |
| WEB-12 | 独立静态 SPA 本机托管 | core 可选同源挂载 / Electron | 保持独立仓库与 CLI；跨域配置成本；同源可减少 CORS 但需 core 变更审批 |
| WEB-13 | 只读有限任务看板 | 多 Agent 编排 / React Flow | V0.4 单槽，避免假装有全局调度；V0.6/0.7 再扩展 |

不强制安装 Monaco、React Flow、Redux、Electron、Node 服务端、Docker；不引入新的数据库、记忆系统。具体依赖版本、许可证、漏洞与 API 兼容性在 PoC 锁定。shadcn 组件生成后属于仓库维护代码，升级需要测试，不承诺自动无损升级。
