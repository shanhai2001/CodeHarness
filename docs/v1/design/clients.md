# CLI、API 与 Web 客户端

## CLI 预期接口

```bash
codeharness                    # 当前目录交互
codeharness --cwd /path/project
codeharness run "分析项目" --json
codeharness resume RUN_ID
codeharness sessions
codeharness serve              # 远期 API 模式
```

CLI 使用 Typer、Rich、prompt_toolkit；直接调用 AgentService。API 依赖建议作为可选安装项，CLI 不导入 FastAPI。CLI 读取标准事件，不直接操作 LangGraph。非交互输出采用 JSON Lines 事件，诊断发往 stderr；建议退出码 0 完成、1 失败、2 参数错误、3 等待用户、130 用户取消（实现前固定并测试）。

在已持久化的问题处输入结束（Ctrl+D）或中断输入（Ctrl+C）会保留待回答状态并显示运行 ID；前者返回 3，后者返回 130。用户可用 `resume RUN_ID` 继续，不应将退出输入视为批准或声称运行已取消。

## Web 仓库（后续）

React + TypeScript + Vite；通过 REST/SSE 接入 AgentService，不直接访问数据库与文件系统。主要 feature：chat、sessions、workspace、interactions、diff、settings；远期任务看板。两个仓库独立发布；后端维护 OpenAPI 与事件 JSON Schema，前端生成类型并固定兼容版本。

## API v1 草案

| Method | Path | Semantics |
|---|---|---|
| POST | /api/v1/workspaces | 注册授权目录 |
| GET | /api/v1/workspaces | 查询 |
| POST | /api/v1/sessions | 创建 |
| GET | /api/v1/sessions/{id} | 查询会话 |
| POST | /api/v1/sessions/{id}/runs | 启动 run，返回 ID |
| GET | /api/v1/runs/{id} | 状态 |
| GET | /api/v1/runs/{id}/events | SSE，支持 cursor |
| POST | /api/v1/runs/{id}/resume | 提交 interaction 答案 |
| POST | /api/v1/runs/{id}/cancel | 请求取消 |

SSE 断线不取消任务，Last-Event-ID 映射到 run 内序列号；订阅去重；已过保留期返回明确错误并提供状态/历史查询。后端常驻进程持有任务；CLI 独立模式与常驻服务模式共享协议但不自动共享活跃任务所有权。多客户端接管需独立调度、租约与授权。
