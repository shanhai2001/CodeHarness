# 服务安全与授权

## 威胁模型
本机单用户服务，不是多租户 SaaS；浏览器恶意站点、DNS rebinding、本机其他进程、恶意仓库、工具输出注入、泄漏凭据、路径逃逸均考虑。用户授权的宿主命令仍可能影响工作区之外；没有 OS sandbox 不承诺强隔离。

| 边界 | 强制约束 |
|---|---|
| 监听 | 默认 127.0.0.1；V0.4 拒绝非回环绑定，远程访问另立 ADR |
| Host | 精确可信 host:port allowlist，拒绝任意 Host 与 forwarded host；不默认信任代理头 |
| Origin | 浏览器 Origin 必须精确匹配白名单，拒绝 null/通配；无 Origin 的 CLI 仍须认证 |
| CORS | 默认关闭；显式允许 V0.5 本地开发 origin、必要 method/header；无凭据通配 |
| 认证 | 随机高熵 bearer token，常量时间比较；不接受 URL query/cookie 自动认证 |
| Token | 可信私有文件或环境配置；POSIX 0600，目录 0700；拒绝符号链接和不安全权限；不打印、不提交 |
| Workspace | 可信用户预授权的绝对根目录，canonicalize；API 注册只引用允许范围，不自行扩大授权 |
| Run | 路由逐级核对 run→session→workspace，artifact/interaction 同样核验；未知对象 404 |
| 权限 | 服务默认 read-only；trusted 及扩展授权只能由可信配置/明确用户操作获得，API overrides 不能扩大 |
| 传输 | 本地 HTTP 仅回环；外部 MCP、LLM、Embedding 仍按 V0.2/3 外发策略 |

认证 token 代表本机用户的服务访问权限，不代表每个工具已授权；ASK 与批准摘要仍由 ToolExecutor 强制执行。未经认证的 OPTIONS 只允许最小 CORS preflight，不返回业务信息。健康探针仅最小状态。token 轮换通过可信本地操作，关闭旧 token 流或在短周期复核，禁止在日志写 Authorization、用户敏感内容或模型私有推理。凭据不放子进程环境，按显式 allowlist 传递。

## 资源限制
建议 JSON body 1MiB（实际流式读取累计字节，不能仅信 Content-Length）、每请求有限超时、并发连接和队列限额、分页上限、事件大小限制；限制作用在应用和 ASGI 服务器，拒绝 413/429。长 SSE 使用单独超时，不能使用普通请求全局 30s 截断。输入 Pydantic 校验并禁 extra，错误信息不得回显秘密。避免把 request body 和 headers 全量打日志。

## 文件与产物
artifact 通过授权 ID 查找数据库中的相对路径，限制在私有产物根目录；禁止用户直接传文件路径，拒绝 traversal/symlink、核对大小与文件状态，采用安全打开与文件描述符检查降低 TOCTOU。默认附件下载、安全 Content-Type、nosniff；不执行或内联渲染任意 HTML。测试跨 run ID、符号链接、归档对象、文件替换竞态。项目注册前检查规范路径且不得读取无关用户目录。真实路径约束无法替代 OS sandbox。

## 安全验收
任何未认证或未授权操作不得触发 LLM、Shell、Hook、MCP、文件读写或记忆外发；读取运行状态也应验证作用域。测试从恶意 Origin/Host 发起请求、伪造 ID、重复审批、权限撤销、token 出现在日志、过大请求。当前单用户 token 无法隔离同一用户信任范围内的多个客户端；组织级 RBAC、OAuth、TLS、远程访问、SSO 后置。
