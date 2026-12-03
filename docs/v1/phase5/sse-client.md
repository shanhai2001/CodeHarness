# SSE 客户端、重连与事件归并

遵循 V0.4 持久化后发送、run 内序列号严格递增、至少一次投递、终态关闭流。选择 fetch streaming + eventsource-parser（候选，PoC 确认版本），因为原生 EventSource 不方便传 Authorization header。不要将 token 放查询串；不使用 WebSocket 替代。fetch 检查 status、Content-Type、重定向拒绝，ReadableStream 经 TextDecoderStream（或 streaming TextDecoder）后交 parser，支持 UTF-8 跨 chunk、CRLF、multi-line data、注释心跳。限制单帧和累计缓冲；中途断开的半帧不提交 cursor。

## 单 Run 订阅算法
1. 获取 RunView 与必要消息；首次投影从 sequence=0 重放。最终消息按 ID 作为权威覆盖，历史完整正文与旧 delta 不重复拼接。
2. 请求 GET /runs/{id}/events，Authorization: Bearer；使用 after_sequence=lastApplied 或 Last-Event-ID，不能同时冲突。
3. 校验事件 envelope（version、run/session/workspace、sequence、event_id、data），SSE id 与 sequence 一致；sequence <= lastApplied 去重；若 sequence > lastApplied+1，停止该流并以已应用 cursor 重连。未知同版本事件只在 envelope 合法且安全可跳过时推进 cursor；已知事件 payload 不合法则停流提示契约错误，不跳过关键状态。
4. 原子应用 reducer 和 cursor，不能先保存 cursor 再异步应用事件；渲染可以批处理但不能丢事件。message.delta 按 message_id/attempt；如服务端无 attempt/reset 契约则禁止客户端臆测重试边界，P5-01 核对。message.completed 或 REST 最终消息以完整内容替换。工具按 tool_call_id，交互按 interaction_id，最终状态不可被旧事件回滚。
5. 网络断开仅更新 transport，指数退避 0.5–15 秒含 jitter（候选），尊重 Retry-After，连续失败提示手动重连。心跳超时建议 45 秒，后台 tab 定时器节流需容忍；不因此 cancel。正常终态停止流并刷新最终历史和状态；空流且非终态需重连。WAITING_USER 不是终态。
6. 410 游标过期：丢弃旧投影，刷新 RunView/messages；以服务明确水位重订阅（如 after_sequence=该快照 last_sequence），必要时再刷新状态；没有足够快照重建工具详情时标注“历史增量不可用”，不得假装完整。若终态直接显示权威结果。
7. route 切换只取消订阅；每个连接/Run 一个共享 subscription，引用计数，避免 StrictMode 与重复组件造成重复流。默认仅前台选中 run 实时订阅；看板用有界轮询（建议 5 秒，隐藏页降低频率）。刷新后从 0 或明确快照水位恢复，不单独持久化 cursor 以免丢投影。

## 事件模型
`message.delta`、`message.completed`、`tool.started/output/completed/failed`、`interaction.requested/resolved`、`run.waiting_user/completed/failed/cancelled` 等沿用真实 schema；V0.2/3 的 memory/compaction/skill/hook 事件以可选诊断卡展示，不捏造 payload。心跳非业务事件。所有未知事件内容按文本处理，拒绝危险 HTML。事件 ID 不使用 JS 不安全整数：若 sequence 超过 MAX_SAFE_INTEGER，明确契约异常，未来改字符串需版本协商。

## 内存与性能
渲染 delta 以 requestAnimationFrame 或 30–50ms 批处理；协议处理和 cursor 不依赖帧率。长工具输出走 artifact 或明确截断，不保留无界原始帧数组；保留结构化投影及有限诊断环形缓冲。历史分页/虚拟化按基准测试引入，不能虚拟掉当前审批焦点。若内存预算超限，停止订阅并以安全快照重建，标明细节缺失。
