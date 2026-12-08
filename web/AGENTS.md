# CodeHarness-Web 开发约束

## 边界

- 前端只通过公开 REST API 和 SSE 访问 CodeHarness 后端。
- 不引用后端 Python 源码，不修改 `sys.path`，不要求后端目录存在于相邻位置。
- 不把访问令牌、模型密钥或后端凭据写入 Vite 环境变量、源码或构建产物。
- 工作空间、Shell、Skills、MCP、模型和 Agent 数据属于后端环境；前端只能选择后端机器上的路径。

## 连接配置

- 所有 REST、健康检查、SSE 和下载请求必须通过 `src/services/connection.ts` 构造地址。
- 优先级：浏览器保存的运行时配置 > `VITE_BACKEND_URL` > `http://127.0.0.1:8888`。
- 同源反向代理使用 `same-origin` 模式；独立部署使用明确的 HTTP(S) 源。
- 切换后端时必须关闭旧 SSE、清理待恢复请求，并隔离工作空间与会话状态。
- 不新增写死的 `localhost`、`127.0.0.1`、端口或 `/api` 请求地址；默认值只能存在于连接配置模块和环境示例中。

## 开发流程

- 开始前运行 `git status --short --branch`，禁止直接在 `main` 开发。
- 任务分支使用 `feat/<name>`、`fix/<name>`、`test/<name>` 或 `docs/<name>`。
- 使用 `npm ci` 保持锁文件一致。
- 提交前至少运行 `npm run type-check`、`npm run lint`、`npm test` 和 `npm run build`。
- 使用 Conventional Commits；只暂存本次相关文件。
- 不推送远端、不合并 `main`、不重写历史，除非用户明确授权。

## 契约与安全

- `contracts/openapi.json` 是后端导出的快照；接口变更必须同时更新快照和兼容性说明。
- 不假设 CORS 等于认证。远程后端必须使用 HTTPS、认证和受控 CORS。
- 明确标注远程访问限制，不把本机开发配置描述成安全的公网部署方案。
