# CLI、部署与可观测性

## 使用方式（目标示例）
```bash
uv sync --extra api
codeharness serve --host 127.0.0.1 --port 8765
# 另一个终端，凭据从可信本地配置读取
codeharness --server http://127.0.0.1:8765 run '分析登录模块' --json
codeharness --server http://127.0.0.1:8765 resume RUN_ID
codeharness --server http://127.0.0.1:8765 sessions
```
现有 CLI 参数名称优先保留，新增 server 参数在 P4-08 定型；不把 token 作为命令行明文参数。服务模式使用轻量 httpx 异步客户端；独立模式仍直接 AgentService，默认不要求服务。客户端不自动切换到独立模式（避免重复执行）；服务不可用明确报错。非交互 JSONL stdout 保持机器可读，日志 stderr；退出码沿用 V0.1 实际契约。非交互 WAITING_USER 返回 run_id 和等待退出码；重新连接不创建新 run。Ctrl-C 在服务模式默认仅断开订阅并提示 run 继续，显式 cancel 才取消；独立模式保留原取消行为。此差异需要帮助文档和测试。

## 发布与运行
macOS ARM64 / Linux 本地安装验证，单 Uvicorn worker，无 reload；不需要 Docker、Redis、PostgreSQL。V0.4 不开发系统 tray、自启动、守护进程安装器、外部远程访问。进程前台常驻即可，用户可自行使用操作系统进程管理，不能承诺应用崩溃后自动续跑。服务可选 extra，不修改前端仓库。发布版本保留 uv.lock、OpenAPI、事件 schema、升级/回滚指南。

## 可观测性
结构化日志字段 timestamp,level,correlation_id,run_id,workspace_id（仅 ID）,component,error_code,duration_ms。记录调度队列长度、活跃/等待数、事件写入延迟、SSE 连接数、重连数、SQLite busy 次数、租约失败、恢复核对结果。默认本地日志和脱敏诊断，不强制 Prometheus、OpenTelemetry collector 或外部遥测；未来按需接入。禁止记录 Bearer token、完整请求 body、模型私有推理。日志轮转建议大小/保留期由用户配置，删除历史事件不等于删除日志。

## 故障操作指南
- 端口占用：明确失败，释放数据锁，不自动扫描并占用新端口。
- 数据目录占用：提示关闭独立 CLI 或服务，禁止删除锁文件/强杀未知进程。
- 服务重启：查询 run 状态与 pending interaction，必要时人工核对 UNKNOWN；不直接重复原命令。
- SSE 断线：使用已处理 cursor 重连；无明确 run_id 时查询 session runs。
- 数据库损坏：停机备份、恢复同批数据、执行 integrity_check 与对账；不直接改 checkpoint 内部表。
- memory 锁冲突：遵循 V0.2 已验证显式降级规则，不改为跨项目无过滤检索。
