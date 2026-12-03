# SSE、事件重放与背压

沿用原 AgentEvent v1：version,event_id,sequence,session_id,run_id,agent_id,workspace_id,type,timestamp,data。每 run sequence 严格递增，持久化后才发布；事件订阅至少一次，客户端按 run_id+sequence 去重。HTTP 连接与执行生命周期独立。

```text
id: 12
event: agent
data: {"version":"1.0","event_id":"evt12","sequence":12,"session_id":"s1","run_id":"r1","agent_id":"a1","workspace_id":"w1","type":"tool.started","timestamp":"2026-12-01T00:00:00Z","data":{"tool_call_id":"t1","name":"read_file"}}

: ping

```
Content-Type text/event-stream; Cache-Control no-cache；代理环境按需禁缓冲。心跳注释建议 15s，非 AgentEvent 不持久化不增加 sequence。优先使用锁定 FastAPI 版本的原生 EventSourceResponse，若无或无法满足契约则用 StreamingResponse + 小型确定性编码器；不能直接把 JSON 字符串二次编码。测试 UTF-8、换行、空行、JSON escaping、断包。

## 读取算法（无丢失窗口）
1. 在发送响应头前认证、授权、校验 run/cursor/连接配额。after_sequence 与 Last-Event-ID 同时存在且不一致返回 400。默认 0；负数、非整数、超出 last_sequence 返回 400；cursor 小于 earliest_sequence-1 返回 410。
2. 查询 `WHERE run_id=? AND sequence>? ORDER BY sequence LIMIT 100`，关闭事务后 yield；发送过程中不持有数据库连接。每次仅将实际已交给流的最后序列作为服务端局部 cursor；客户端只保存完整解析且应用成功的序列。
3. 批次为空时等待轻量通知或最多 1s 超时，再从 DB 读；通知只是唤醒优化，先查询再等待导致的丢通知由定时扫描兜底。不要以广播队列作为唯一历史来源。
4. 如果观察到终态且已经读取至终态序列，结束流；对已经读完终态的重连返回 200 空流后关闭，客户端根据 RunView 停止重连。WAITING_USER 不是终态，保持心跳或由客户端主动断开。
5. disconnect、send timeout 或取消订阅只清理订阅资源，不调用 cancel_run。运行中 auth revoke 时关闭流，客户端重新认证；不追加伪造 run.failed。

## 背压与事件量
服务端按页拉取，不给每订阅者建立无限队列；并发订阅上限建议总计 32、每 run 8，慢连接写超时建议 30s，达到上限 429。增量文本可在持久化前按 50ms/4KiB 合并（建议值），message_id 和重试 attempt 边界不得混淆；flush 在工具、交互、终态前完成。工具输出超限走 artifact 引用，避免巨大事件；不截断必需交互/终态。已提交 delta 不改写；最终消息才是完整历史权威。重试模型流时明确 attempt/reset 语义，旧客户端兼容性先验。没有持久化成功的 delta 不保证崩溃后可重放。

## 客户端恢复
初次读取 RunView + 事件从 0 重放；重连指数退避含 jitter，携带最后成功处理序列。浏览器 V0.5 使用 fetch streaming，Authorization 请求头；原生 EventSource 无自定义任意 header 的常规接口，不把 token 放 URL。遇 410 重新获取 RunView 和 messages，提示丢失部分增量；重新订阅当前安全 cursor，终态无需订阅。GET 状态与历史并非跨接口原子快照，按序列和消息 ID 合并。默认 V0.4 不自动裁剪事件；仅预留未来 410 语义。若确需清理，不在活跃 run 裁剪，记录 earliest 水位。
