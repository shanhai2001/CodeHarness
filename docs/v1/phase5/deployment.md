# 工程初始化、发布与部署

使用独立 Git 仓库 `codeharness-web`，Node.js 选择与锁定 Vite 兼容的维护中 LTS，pnpm 通过 packageManager 固定版本，提交 pnpm-lock.yaml；React/TS/Vite 版本在 P5-02 根据兼容性测试确定，不在设计中虚构版本。ESLint + Prettier + tsc --noEmit；Vitest + Testing Library + MSW；Playwright 真浏览器，axe 自动可访问性补充人工检查。

目标命令（由 P5-02 实现 package scripts）：
```bash
pnpm install --frozen-lockfile
pnpm dev --host 127.0.0.1 --port 5173 --strictPort
pnpm typecheck
pnpm lint
pnpm test
pnpm test:e2e
pnpm build
```
core 另一个终端按 V0.4 实际命令启动 `codeharness serve --host 127.0.0.1 --port 8765`；可信配置授权前端 Origin；浏览器手工输入 token。默认不使用 Vite proxy 隐藏 CORS，不在前端环境变量注入密钥。`vite preview` 只用于本地构建验收，不宣称生产服务器。正式本机静态托管选择支持 SPA history fallback、安全响应头、回环监听的方式并写运行指南；可选 core 静态挂载需审批。

## 双仓库协作
前端依赖的是发布契约而非 core Python 源码路径。CI 保存 manifest: core_commit, api_major, openapi_sha256, event_schema_sha256, web_commit（发布时生成）；生成类型与 fixture 校验必须通过。若 core 需要补接口，单独分支、测试、独立提交并人工合并，先发布兼容契约再合并 web 依赖它的分支。禁止跨仓库一次 git commit 或自动推送。前端发布静态 dist 和 manifest；core CLI 不依赖 Node 或前端构建；旧版本兼容或明确阻止操作。回滚 web 静态包不回滚 SQLite；若 core migration 需要回滚走原方案。

## 运行诊断
状态区显示连接、API major、当前 run ID、重连次数、最后成功事件时间；只在服务提供 usage 时显示消耗。错误面板可复制脱敏 correlation_id，不发送外部遥测。离线只说明连接失败，不模拟运行完成；重连先重新认证再恢复。性能测量记录浏览器/硬件、冷/热缓存、真实与 mock 区分。
