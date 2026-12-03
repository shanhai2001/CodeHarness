# Embedding 模型选型与实验

未锁定模型。优先对比 Qwen3-Embedding-0.6B、BGE-M3 与用户授权的 OpenAI-compatible embedding API（如 text-embedding-3-small）；本地优先验证 CPU/Apple Silicon，必要时评估 GPU，不要求购置硬件。不默认下载大型模型，不默认向 API 发送项目内容。

| 候选 | 取舍 |
|---|---|
| Qwen3-Embedding-0.6B | 多语言及代码相关能力值得验证；模型加载、指令模板、维度与 CPU 延迟需测试 |
| BGE-M3 | 多语言，公开模型卡支持 dense/sparse 等；此阶段只验证 Mem0 可用的 dense 路径，不自动引入混合索引 |
| 用户配置 API | 本地资源开销低；网络、费用、隐私及版本稳定性需授权和测试 |

以同一记忆语料和查询集测 Recall@5、Precision@5、MRR、p50/p95、冷启动、峰值 RSS、磁盘、每千条成本。中文、英文、混合错误日志、函数名、语义改写、难负例各覆盖。固定模型 revision、tokenizer、query/document 模板、归一化方式、向量维度和相似度；不能混用不同 fingerprint 向量。向量维度从实际模型配置及实测输出取得，不硬编码 1536。

建议门槛：Recall@5≥0.85、MRR≥0.70（固定有答案查询）；无答案集误召回率≤0.10；本地热查询 p95≤2s（单条短查询、目标机器、含 embedding 与搜索、不含提取 LLM）。资源门槛由 P2-01 基于实际硬件冻结；可调整但必须在看结果前记录，未通过须说明。费用以实际 usage 和当期单价计算，不估造。

P2-04 输出实验报告及首选/备选；P2-05 验证 Mem0 官方 adapter 兼容后锁定依赖，失败不自动改选。切换模型需要重建、备份、校验数量/检索质量和回滚，原数据不自动删除。
