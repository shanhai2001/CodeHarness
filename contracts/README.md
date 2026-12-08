# API 契约快照

`openapi.json` 由 FastAPI 生成，是发布前可追溯的 REST 契约快照。

更新：

```bash
python scripts/export_openapi.py --output contracts/openapi.json
```

SSE 事件不在 OpenAPI 内，必须由后端事件测试和前端消费测试共同保障。
