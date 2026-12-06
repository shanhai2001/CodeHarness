# CodeHarness 模型思考强度设计

## 1. 设计目标与范围

支持多 Provider、多模型的原生思考等级选择，复用 Models.dev 的模型能力元数据，不自行维护完整的模型数据库，也不在 Agent 层定义统一的推理预算。

- 模型支持哪些等级，就展示哪些等级；不强制所有模型支持 Low / Medium / High。
- 支持原生 Effort 和 Thinking 开关；仅支持 Token Budget 的模型暂不开放手动调节。
- 不实现自动探测、动态预算、自动强度调整、通用 Variant 系统。
- 在已有 Model Registry、Model Adapter、Agent Runtime 和前端组件中实现，不新增独立服务。

## 2. 模型能力从哪里获取

参考 OpenCode，使用 Models.dev 作为公共模型能力数据源。Provider API 或用户配置负责确定实际可用的模型，Models.dev 负责补充模型能力；公共目录中的模型不代表当前账户一定有调用权限。

### 2.1 Models.dev 接入

优先使用 V2 供应商 API：`GET https://models.dev/experimental/v2.0/providers/{provider_id}.json`；V2 不可用、缺少模型或推理字段无效时使用 V1 `GET https://models.dev/api.json`。根据 Provider ID 和 Model ID 精确匹配。

V2 的 `capabilities.reasoning` 表达 supported、toggle、effort 和 default；V1 的 `reasoning_options` 用于兜底。仅有 supported 不等于可以控制开关，且不能推断具体等级。

```bash
curl -fsSL https://models.dev/api.json -o models.json
jq --arg provider 'openai' --arg model '<model-id>' \
  '.[$provider].models[$model] | {reasoning, reasoning_options}' models.json
```

以下为 V1 结构示意（不是某个具体模型的实测响应）：

```json
{
  "reasoning": true,
  "reasoning_options": [
    { "type": "effort", "values": ["low", "medium", "high"] }
  ]
}
```

### 2.2 解析规则

| 元数据 | 处理方式 |
| --- | --- |
| `type: effort` | 保留实际支持的非空等级值，不补造其他等级 |
| `type: toggle` | 仅在适配器确认支持开启或关闭时展示对应选项 |
| `type: budget_tokens` | 忽略，不生成等级，不分配预算 |
| `reasoning: true`，但没有明确控制选项 | 不展示强度选择器 |
| 无匹配记录或未知字段 | 不猜测，使用默认调用行为 |

`null` 或元数据中的 `default` 不应当作为字面值发送给厂商。仅当该协议明确规定可省略对应参数时，将其表示为 Default。若同时支持 effort 和 toggle，只展示适配器能够准确表达的组合，例如 Off 与多个原生等级，不生成重复或含义不明确的选项。

### 2.3 数据来源优先级

1. 用户针对实际 Provider + Model 配置的显式能力覆盖（包括关闭强度控制）。
2. 已接入的厂商官方能力查询结果（仅使用明确声明的字段；首期不要求新增所有厂商的查询接口）。
3. Models.dev 对应 Provider + Model 的元数据。
4. 无可靠数据：隐藏选择器，调用时省略可选思考参数。

上层来源存在明确的空列表或关闭声明时，不应回退到下层重新开启。只有字段未提供时才回退。自定义中转服务不得仅凭模型名称继承官方 Provider 能力；可由用户显式指定可信的目录映射，并确认协议兼容。即使目录声明支持，也必须由实际 Adapter 确认能够序列化相应控制参数。

### 2.4 缓存策略

- 优先读取已有本地缓存；首次无缓存时尝试获取远程目录。
- 供应商或模型首次配置时获取数据，显式刷新时重新获取；不进行定时刷新。
- 网络失败、响应格式无效时保留最后一次有效缓存；完全没有缓存时仍允许基础模型调用。
- 验证 JSON 结构后原子替换缓存；正常 Agent Run 不访问 Models.dev。
- 保留最后一次有效缓存，V2 不可用时回退 V1。

## 3. 统一模型能力结构

以下为接口契约示意，使用 TypeScript 表达，不要求改变现有实现语言或目录结构。

```ts
interface ReasoningOption {
  id: string;
  label: string;
}

interface ReasoningConfig {
  options: ReasoningOption[];
  defaultOption?: string;
}

interface ModelInfo {
  providerId: string;
  id: string;
  displayName: string;
  reasoning?: ReasoningConfig;
}
```

- `reasoning` 缺失或 `options` 为空：当前没有可展示的手动选项，不等于模型没有推理能力。
- `options` 使用开放字符串 ID，允许未来新增 `max`、`xhigh` 等原生值。
- `defaultOption` 仅在已明确获得可信默认值或用户显式设置时填写，并且必须属于 `options`。
- 未知默认值不强行设为 Medium。Default 是界面保留选项，代表不主动覆盖厂商默认参数，不是自动路由。
- 模型身份使用实际配置的 Provider ID 与 Model ID 的组合；不要用裸 Model ID 作为全局唯一键。

示例：

```json
{
  "providerId": "openai",
  "id": "example-model",
  "displayName": "Example Model",
  "reasoning": {
    "options": [
      { "id": "low", "label": "Low" },
      { "id": "medium", "label": "Medium" },
      { "id": "high", "label": "High" }
    ]
  }
}
```

## 4. 模块职责与数据流

```mermaid
flowchart TD
    A[Provider 可用模型 / 用户配置] --> C[Model Registry]
    B[Models.dev 本地缓存] --> C
    C --> D[能力解析与 Adapter 支持校验]
    D --> E[前端模型列表与思考等级]
    E --> F[Agent Runtime: Run 配置快照]
    F --> G[Model Adapter: 参数序列化]
    G --> H[实际模型 API]
```

| 模块 | 职责 |
| --- | --- |
| Model Registry | 目录读取、精确匹配、覆盖配置、生成统一模型能力 |
| Model Adapter | 声明可序列化的控制方式，校验协议并构造请求参数 |
| Frontend | 根据后端返回的 options 渲染选择器，不硬编码模型规则 |
| Agent Runtime | 解析选择、保存本次 Run 的有效模型配置并传递给 Adapter |

复用已有模型列表接口，在模型元数据中增加 `reasoning` 即可；无需新增独立的思考等级查询接口。

## 5. 前端交互与请求契约

模型和思考等级独立选择，例如 `[Model A ▼] [High ▼]`。

- 首次选择：使用模型配置的默认值，否则显示 Default（如果适配器允许省略）。
- 切换模型：恢复该 Provider + Model 上一次的合法选择；没有历史值则回到默认。
- 历史选择失效：清除失效偏好并回到默认，不沿用其他模型的等级。
- 无可调选项：隐藏思考强度控件。
- 仅有开关：显示实际支持的 On / Off 选项。

请求契约示意：

```ts
interface ModelSelection {
  providerId: string;
  modelId: string;
  reasoningEffort?: string | null;
}
```

- 字符串：显式选择原生等级或受支持的开关 ID。
- `null`：显式选择 Default，清除当前模型已保存的强度偏好，使用厂商默认行为。
- 字段缺失：没有本次覆盖，按已保存偏好和模型默认值解析。

优先级：本次显式选择 > 当前模型历史偏好 > 模型配置默认值 > 厂商默认行为。显式 Default 跳过历史偏好及本地模型默认值。

## 6. Model Adapter 参数适配

不将 Models.dev 原始 JSON 直接发送给模型，也不由前端拼接厂商参数。Adapter 按实际协议和模型能力转换。

| 协议 | 示例参数（以该模型实际支持为准） |
| --- | --- |
| OpenAI Responses | `reasoning: { effort: "high" }` |
| OpenAI Chat Completions | `reasoning_effort: "high"` |
| Anthropic Messages | `output_config: { effort: "high" }`，并按该模型要求配置 Thinking 模式 |
| Gemini | `thinkingConfig.thinkingLevel`（SDK / REST 字段及枚举按实际协议） |
| 自定义兼容接口 | 使用该 Adapter 已明确支持的字段，不假定兼容所有 OpenAI 参数 |

上表为协议示例，不构成所有模型均支持这些字段的承诺。只支持预算的模型不暴露预算配置；若调用协议存在必填参数，复用 Adapter 已有的厂商默认配置，无法合法构造请求则报告配置错误，不人为定义等级预算映射。

后端应拒绝不在有效选项中的显式值；不得将 High 静默降为 Low。厂商拒绝参数时返回可理解的错误，允许用户选择 Default 或修正能力覆盖，不自动重试为另一等级。

## 7. Agent Run 行为

在 Run 开始前解析一次有效模型和思考配置，并将它们写入已有 Run 配置快照。主 Agent 在该 Run 内的多次 LLM 调用使用相同设置；用户在界面切换模型或等级仅影响下一次 Run。

如果现有系统支持模型故障转移或独立子 Agent，应分别按目标模型能力重新解析其配置，不能盲目复用原模型的等级。本设计不新增故障转移或子 Agent 功能。

## 8. 最小实施步骤

1. 在现有模型注册模块增加 Models.dev V1 读取与缓存，按 Provider + Model 匹配。
2. 解析 `reasoning_options`，过滤预算和未知控制方式，合并显式覆盖并校验 Adapter 能力。
3. 在现有模型列表响应增加 `reasoning`；前端增加动态下拉选择器。
4. 扩展已有模型调用配置，Adapter 负责参数转换和错误处理。
5. 复用现有偏好存储与 Run 配置，加入以下测试。

## 9. 验收标准

| 场景 | 预期结果 |
| --- | --- |
| 目录声明 low / high | 仅展示 Low / High 和合法的 Default，不生成 Medium |
| 推理能力为 true 但无选项 | 隐藏选择器，不凭空生成等级 |
| 仅支持 Token Budget | 不展示预算控件，不生成预算等级 |
| 用户覆盖为空列表 | 禁用目录中的手动选项 |
| 不同 Provider 存在同名模型 | 分别解析能力、保存偏好 |
| 自定义中转无匹配或协议未知 | 不猜测可用等级 |
| Adapter 不支持目录声明的控制 | 不暴露该控制 |
| 用户显式发送非法等级 | 后端拒绝并返回清晰错误 |
| 显式选择 Default | 清除偏好，使用厂商默认行为 |
| 缓存刷新失败 | 保留有效旧缓存，基础调用不受阻塞 |
| Run 中切换强度 | 当前 Run 保持快照，下一次 Run 使用新设置 |

## 10. 参考资料与实现边界

- [Models.dev 官方仓库与 API 说明](https://github.com/anomalyco/models.dev)：确认 V1 API 与 V2 元数据的关系。
- [Models.dev 公共 API](https://models.dev/api.json)：首期数据源。
- [OpenCode Models 官方文档](https://opencode.ai/docs/models/)：参考模型目录、推理能力和按模型生成选项的设计。
- [OpenCode Variant 源码](https://github.com/anomalyco/opencode/blob/dev/packages/core/src/plugin/variant.ts)：供实现时核对参数适配思路。
- [OpenAI Codex App Server](https://developers.openai.com/codex/app-server)：参考模型能力由后端提供给客户端的接口设计。

本方案于 2026-12-06 根据公开资料整理。未读取 CodeHarness 当前源码，接口名称、缓存位置及偏好存储方式需与现有实现对齐；未实际运行 Models.dev 接入或厂商请求，落地时应以真实响应及 Adapter 测试为准。选择 V1、24 小时缓存、Default 语义及非法参数拒绝均是本方案的简化决策，不是外部项目强制规定。
