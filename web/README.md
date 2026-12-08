# CodeHarness-Web

CodeHarness 的 Web 客户端，用于管理后端工作空间、会话、Agent 运行、模型供应商、Skills、MCP、记忆和监控。

前端与后端是两个独立项目，只通过公开 REST API 和 SSE 通信。前端仓库不包含、也不需要后端 Python 源码。

## 环境要求

- Node.js 20+
- npm 10+
- 可访问的 CodeHarness API 服务

当前前端版本为 `0.5.0`，推荐连接 CodeHarness API `0.4.x`。

## 安装与启动

```bash
npm ci
cp .env.example .env.local
npm run dev
```

打开 `http://127.0.0.1:5173`。

默认连接 `http://127.0.0.1:8888`。也可以在前端“设置 → 通用 → 后端连接”中：

- 填写独立后端地址并测试连接。
- 选择“同源反向代理”，适用于同一域名转发 `/api` 和 `/health` 的部署。
- 恢复构建时默认连接。

保存新的后端地址后，当前浏览器中的工作空间、会话和待恢复请求会被清空，避免把请求发往旧实例。

## 连接配置

连接优先级：

1. 浏览器保存的运行时配置
2. 构建时 `VITE_BACKEND_URL`
3. `http://127.0.0.1:8888`

`.env.example`：

```bash
VITE_BACKEND_URL=http://127.0.0.1:8888
VITE_PROXY_TARGET=http://127.0.0.1:8888
```

`VITE_PROXY_TARGET` 只用于 Vite 开发代理。`VITE_BACKEND_URL=same-origin` 表示使用同源部署。

所有请求地址由 `src/services/connection.ts` 统一生成，禁止在组件中新增写死的后端地址。

## 构建与预览

```bash
npm run type-check
npm run lint
npm test
npm run build
npm run preview
```

构建产物在 `dist/`。`vite preview` 只用于本地验收，不作为生产静态服务器。

## API 契约

- 后端 FastAPI/OpenAPI 是 REST 契约来源。
- `contracts/openapi.json` 保存前端验证过的 API 快照。
- SSE 事件类型和结束语义由前后端测试共同保障，不在 OpenAPI 中表达。
- 后端接口变化时，先更新快照和兼容性说明，再修改客户端。

## 远程访问与安全

- 工作空间路径、Shell、Skills、MCP、模型密钥和 Agent 数据都属于后端机器。
- 前端选择目录时，选择的是后端机器上的路径，不是浏览器所在电脑的路径。
- 后端当前是本地优先服务，不应在未认证的情况下直接暴露到公网。
- 跨源访问要求后端配置准确的 CORS 来源；CORS 不是认证。
- 远程部署必须使用 HTTPS 或安全隧道并增加认证，REST 和 SSE 都必须受保护。
- 不要把访问令牌写入 `VITE_*` 环境变量或公开构建产物。

## 故障排查

- 页面显示网络错误：先确认后端 `/health` 可访问。
- 浏览器提示 CORS：确认后端 `CODEHARNESS_API_CORS_ORIGINS` 包含当前页面的完整来源。
- 后端端口变更后无法连接：在“设置 → 通用 → 后端连接”修改地址，不需要重新构建。
- 监控页在远程后端返回 403：监控当前只允许后端本机访问。

## 项目结构

```text
src/
├── components/       # 页面组件和设置面板
├── features/         # 监控等独立功能
├── hooks/            # Agent 会话、SSE 和数据查询
├── services/         # API 客户端与连接配置
├── store/            # Zustand 状态
└── types/            # 前端类型
contracts/            # OpenAPI 快照
```

## 相关项目

- 后端：CodeHarness（GitHub 地址待发布后补充）
- 工作空间说明：由 CodeHarness-One 顶层文档维护

## 许可证

MIT License，详见仓库根目录 `LICENSE`。
