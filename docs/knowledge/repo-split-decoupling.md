# 前后端拆仓与连接配置

## 现象

前后端位于同一仓库时，前端通过 Vite 代理和写死的 `/api`、`/health` 请求后端；拆仓后如果把前端单独构建，请求仍会发往前端自身域名。远程跨源访问还会被浏览器 CORS 拦截。

## 根因

- 组件、API 客户端和 SSE 各自维护请求地址。
- Vite 代理目标和缓存目录写死为兄弟目录。
- 后端没有显式 CORS 白名单。
- 手写 TypeScript 类型与 FastAPI 路由缺少快照或契约测试。

## 方案

- 所有浏览器请求通过 `web/src/services/connection.ts` 生成地址。
- 连接优先级为浏览器运行时配置、`VITE_BACKEND_URL`、本机默认地址。
- 保存或重置后端地址时清理待恢复请求、工作空间和会话，并广播连接变更事件。
- 后端使用 `CODEHARNESS_API_CORS_ORIGINS` 配置精确来源，拒绝通配符、凭据、路径和查询参数；默认只监听 loopback。
- 后端导出 OpenAPI 快照，前端测试验证核心 REST/SSE 路径。
- 独立发布前通过 `git subtree split` 保留前端历史，再在后端移除 `web/`。
- 干净环境安装必须声明 `sqlalchemy[asyncio]`；仅安装 `sqlalchemy` 会在异步 API 启动时因缺少 `greenlet` 失败。

## 验证

- 前端连接配置、OpenAPI 快照和 RequestRecovery 共 14 项 Vitest 通过。
- 后端 CORS、启动命令和 API/Agent 回归 74 项通过。
- 全新克隆干净安装后，后端 API `/health` 和 CORS 预检通过；前端 `npm ci`、测试、类型检查、Lint、构建和开发服务器启动通过。
- 修改后端地址不需要重新构建前端。

## 边界

CORS 不是认证。后端当前是本地优先服务；远程部署必须额外提供 HTTPS 或安全隧道、认证以及受控 CORS。工作空间目录选择作用于后端机器，不是浏览器所在电脑。
