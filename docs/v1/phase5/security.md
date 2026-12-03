# Web 安全、连接与权限

本机单用户模型，不提供多租户隔离。浏览器是非可信客户端，所有权限判断由 core 强制执行。默认仅允许连接明确配置的回环地址（127.0.0.1、经确认的 localhost/IPv6 回环）；URL parser 精确核验 scheme/host/port、禁止 userinfo/query/hash、拒绝非回环、重定向和任意代理目标。V0.5 初始支持 HTTP 回环；非回环/TLS/远程访问另立 ADR。连接失败不自动切换目标。

## 凭据与浏览器存储
Bearer token 用户从可信本地服务配置获得并粘贴，掩码输入；不存 localStorage、sessionStorage、IndexedDB、URL、日志、遥测、VITE_* 或打包产物，不在页面回显，不自动写剪贴板。仅内存保留；刷新重新连接是有意取舍。token 轮换/401/退出清理所有请求和敏感 cache。主题、布局等非敏感偏好可本地保存。无 Service Worker/离线缓存。请求 credentials: omit，Authorization header 显式传递。连接测试使用已认证最小业务读接口及契约版本检查；健康接口不能代替认证。

## Origin 与交付
开发建议 Vite 127.0.0.1:5173，strictPort，后端可信配置显式加入精确 Origin；不使用任意 CORS wildcard、不绕过 Host/Origin 检查、不在生产开放 Vite dev server。生产优先验证独立静态站点本机回环托管，固定端口并加入后端 Origin allowlist；可选由 core 挂载已构建静态资产实现 same-origin，必须经独立批准，保持 API 路由优先且认证不降级。前端项目不能通过 UI 修改后端 allowlist。

## 内容安全
React 默认文本转义；Markdown 采用 react-markdown + remark-gfm，禁 raw HTML（skipHtml、不接 rehype-raw），链接协议与目标白名单，外部链接显式点击、noopener/noreferrer，默认禁远程图片；代码高亮仅安全节点，禁止 dangerouslySetInnerHTML。工具、Skill、MCP、模型输出视为不可信。生产 CSP 建议 default-src 'self'; script-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; connect-src 仅精确本机服务 origin；style-src 按实际组件最低权限验证；部署时使用 HTTP header（frame-ancestors 不能靠 meta）。开发 HMR 单独配置，不放宽生产策略。静态服务 nosniff、Referrer-Policy no-referrer；不加载 CDN 字体或脚本。

## 防滥用
前端禁用按钮不是授权；所有资源访问仍验证 workspace/session/run，所有工具经 ToolExecutor；不提供 token 管理、任意路径浏览、Shell 直通、trusted 权限提升入口。测试 XSS payload、恶意链接、token 泄漏、跨连接缓存污染、拒绝审批、伪造 ID、恶意 Origin/Host、同一请求重复执行。依赖锁定、审计高危漏洞、避免不可信 postinstall，升级记录 ADR；无实际沙箱承诺。
