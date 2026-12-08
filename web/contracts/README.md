# API 契约快照

`openapi.json` 由后端导出，前端只消费公开 REST/SSE 契约。

更新方式（在后端仓库执行）：

```bash
python scripts/export_openapi.py --output ../CodeHarness-Web/contracts/openapi.json
```

SSE 事件不属于 OpenAPI。前端事件消费以 `src/hooks/useAgentConversation.ts` 和 `src/types/index.ts` 为准，并应由后端事件测试保障。
