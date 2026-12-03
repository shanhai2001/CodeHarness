# 参考资料与版本验证

## 本地设计基线
- [V0.3 设计入口](../phase3/README.md)
- [V0.3 集成设计](../phase3/integration.md)
- [V0.2 持久化增量](../phase2/persistence-config-events.md)
- [V1.9 API 契约](../protocols/api_contract.md)
- [V1.9 数据库设计](../database/physical_design.md)

## 公开参考（2026-12-03 查阅）
- [FastAPI lifespan](https://fastapi.tiangolo.com/advanced/events/)：资源初始化与关闭边界。
- [FastAPI SSE](https://fastapi.tiangolo.com/tutorial/server-sent-events/)：原生 SSE 接口、心跳；是否适配锁定版本须 PoC。
- [FastAPI SSE reference](https://fastapi.tiangolo.com/reference/sse/)：事件编码类型。
- [Uvicorn settings](https://uvicorn.dev/settings/)：worker、reload、优雅退出参数。
- [Uvicorn server behavior](https://uvicorn.dev/server-behavior/)：流控和退出行为。
- [MDN SSE](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events)：事件格式、id、重连。
- [SQLite WAL](https://www.sqlite.org/wal.html)：读写并发限制、busy 和 WAL 文件生命周期。
- [SQLite PRAGMA](https://www.sqlite.org/pragma.html)：连接和持久化参数。

公开资料用于确认能力，不等于已经验证 CodeHarness 集成。P4-01 记录实际源码接口和版本；不盲用最新版，不根据示例假定完整语义。
