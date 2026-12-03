# 配置、错误和运行约束
默认数据目录 ~/.codeharness（可由环境变量 CODEHARNESS_HOME 覆盖）；目录仅用户可访问。优先级：内置默认 < 全局配置 < 用户授权的项目配置 < 环境变量 < CLI 参数；强制安全策略不可覆盖。项目内配置默认不自动加载或生成。密钥仅从环境变量或系统凭据读取，不写入快照。未知配置键拒绝；启动时验证模型和目录能力。

```yaml
schema_version: 1
model:
  provider: openai-compatible
  base_url: ${CODEHARNESS_MODEL_BASE_URL}
  api_key_env: CODEHARNESS_MODEL_API_KEY
  model_id: ${CODEHARNESS_MODEL_ID}
  context_window: 65536
  max_output_tokens: 4096
  supports_tools: true
  supports_streaming: true
limits:
  max_iterations: 100
  max_run_seconds: 1800
  max_tool_seconds: 30
  max_tool_output_bytes: 65536
  max_file_bytes: 1048576
permissions:
  mode: read-only
  allow_unsandboxed_shell: false
storage:
  busy_timeout_ms: 5000
```
以上为可配置初始建议，不代表某模型实际能力；未知能力需显式配置并验证。宿主 Shell 信任模式只能由用户在可信配置或 CLI 明确开启，模型与项目文件不能开启。

| 错误码 | 含义 | 处理 |
|---|---|---|
| INVALID_REQUEST | 参数错误 | 返回客户端，不重试 |
| NOT_FOUND | 对象不存在 | 不重试 |
| CONFLICT | 幂等键冲突/会话忙/文件变更 | 重新查询，禁止自动覆盖 |
| PERMISSION_DENIED | 权限拒绝 | 记录，返回工具结果 |
| UNSUPPORTED | 能力缺失 | 明确提示 |
| CONTEXT_LIMIT | 上下文超预算 | 停止，后续压缩策略扩展 |
| MODEL_AUTH | 模型认证失败 | 不重试，脱敏 |
| MODEL_TRANSIENT | 网络/限流 | 限次退避并尊重 Retry-After |
| MODEL_PROTOCOL | 非法响应/工具参数 | 不执行不完整工具 |
| MODEL_TIMEOUT | 模型请求或读取超时 | 清理流；部分输出不得自动重放 |
| TOOL_TIMEOUT | 工具超时 | 清理进程；副作用不明时 UNKNOWN |
| TOOL_FAILED | 可诊断工具失败 | 作为工具结果返回 |
| RECOVERY_REQUIRED | 检查点/外部操作不确定 | 停止并要求核对 |
| CANCELLED | 用户取消 | 清理资源，记录终态 |
| INTERNAL | 未分类错误 | 脱敏诊断，禁止盲目重试 |

公共错误结构 code/message/retryable/details（脱敏）/correlation_id。日志记录 run/session/tool ID、耗时、状态；默认不记录完整 prompt、工具结果或密钥。模型预算、运行时间采用单调时钟；恢复时累计执行预算，人工等待不计入运行时间。CLI 退出码见 clients.md。

V1.6：通过 Pydantic 严格验证配置类型及来源；标量覆盖，字典按已声明字段合并，列表整体替换。环境变量插值只允许显式定义的键，缺失时报错。默认 read-only（保守默认，用户可显式选择 workspace-write）；trusted 和 allow_unsandboxed_shell=true 必须由可信用户来源共同授权，项目配置及模型请求不能开启。模型 ID、base URL 和能力由用户配置；不自动探测并发送密钥至未知地址。

V1.7：Mem0 配置在 V0.2 按已验证 SDK 定义，默认不启用长期记忆；仅可信配置可指定 LLM、Embedding、向量存储路径和外发授权。不得提前暴露虚假可用配置开关或默认发送项目内容。

## V1.8 长期记忆配置草案（仅 V0.2）
以下为 Mem0 SDK 配置片段示意，非当前 CLI 可用配置。具体键名按锁定版本验证，路径由程序展开并限制于可信数据目录。
```yaml
vector_store:
  provider: milvus
  config:
    url: /absolute/path/to/.codeharness/memory/milvus.db
    collection_name: codeharness_memory
    embedding_model_dims: 1536
```
1536 仅示例，必须匹配实际 Embedding 模型维度。另行配置 LLM、Embedding、历史库路径及候选隔离；默认不启用长期记忆，不默认外发数据，不自动开启远程服务。启动失败、锁冲突、维度不匹配必须可见；授权失败不得放宽过滤。

## P1-02 配置输入约束
模型 base URL 仅接受 HTTP(S)，且不能包含用户名、密码、查询参数或片段，避免把凭据写入配置快照；凭据通过环境变量名称引用。环境变量插值仅允许模型 ID 与 base URL 的明确引用，缺失或其他插值被拒绝。项目配置必须显式授权且只能收缩已有权限；可信来源可在后续层明确授予权限。

P1-08：全局配置从数据目录中的 `config.yaml` 读取；数据目录必须为当前用户私有目录，配置文件不能是符号链接或可被其他用户修改，大小不超过 64 KiB，拒绝重复键、YAML 别名和对象标签。默认不读取项目配置。模型的工具及流式能力必须通过可信配置或 `CODEHARNESS_MODEL_SUPPORTS_TOOLS`、`CODEHARNESS_MODEL_SUPPORTS_STREAMING` 显式声明，不能自动推测。
