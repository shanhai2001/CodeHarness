# 模型思考能力实施方案

> 2026-12-06 更新：以下方案保留最初设计供参考。现行策略为首次配置某供应商时后台拉取一次，随后复用本地缓存，不按时间定期刷新；可显式请求刷新。当前供应商由启动配置提供，尚无供应商管理页面。空选项与 null 均隐藏控件。

## 当前状态分析

### 已完成 ✅
1. **基础架构已就绪**
   - `ModelConfig` 中定义了 `ModelChoice` 和 `reasoning_efforts` 字段
   - `OpenAIProvider` 实现了 `with_options()` 和 `reasoning_effort` 参数传递
   - `AgentRunTable` 存储了 `model_id`, `reasoning_effort`, `omit_temperature`
   - API 层支持模型选择和推理强度的请求、验证、持久化
   - 前端实现了模型和强度选择的 UI 组件

2. **现有能力覆盖**
   - 模型选择：支持从配置文件读取可选模型列表
   - 强度验证：后端校验请求的强度是否在模型支持范围内
   - 参数传递：OpenAI 协议的 `reasoning_effort` 参数正确传递
   - 运行快照：每个 Run 保存选择的模型和强度，恢复时沿用
   - 前端交互：输入框工具栏显示模型和强度选择器

### 待实现 🔄

根据 `model_reasoning.md` 设计文档，当前实现**缺少的核心能力**：

1. **Models.dev 能力数据源**
   - ❌ 未接入 Models.dev API
   - ❌ 未实现能力缓存机制
   - ❌ 未实现能力解析和过滤逻辑

2. **动态能力发现**
   - ✅ 配置文件定义模型能力（硬编码）
   - ❌ 未从 Models.dev 动态获取
   - ❌ 未实现多数据源优先级合并

3. **协议适配验证**
   - ✅ OpenAI 协议支持 `reasoning_effort`
   - ❌ 未验证 Adapter 是否能序列化特定控制方式
   - ❌ 未处理 `type: toggle` 和 `type: budget_tokens`

4. **用户能力覆盖**
   - ❌ 未支持用户配置覆盖模型能力
   - ❌ 未支持禁用特定模型的强度控制

## 实施方案

### 架构设计

```
┌─────────────────────────────────────────────────────────────┐
│                      配置层（优先级）                          │
├─────────────────────────────────────────────────────────────┤
│ 1. 用户覆盖配置 (config.yaml / env)                         │
│ 2. Provider 官方 API（未来扩展）                             │
│ 3. Models.dev 缓存（首期数据源）                             │
│ 4. 兜底（无数据时隐藏选择器）                                 │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│              Model Registry（模型能力注册中心）               │
│  - 读取 Models.dev 缓存                                     │
│  - 解析 reasoning_options                                   │
│  - 合并用户覆盖配置                                          │
│  - 校验 Adapter 支持                                        │
│  - 生成统一 ModelInfo                                       │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│                  API 层（模型选项接口）                        │
│  GET /api/model-options                                      │
│  → { models: [{ id, reasoning: { options, default } }] }    │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│                   前端（动态渲染）                             │
│  - 根据 options 渲染选择器                                   │
│  - 无 options 时隐藏控件                                     │
│  - 支持 Default 选项（清除偏好）                             │
└─────────────────────────────────────────────────────────────┘
```

### 实施步骤

#### Phase 1: Models.dev 接入（核心）

**目标**: 实现 Models.dev 目录的读取、缓存和能力解析

**文件清单**:
```
src/codeharness/agent/
  - model_registry.py         # 新建：模型能力注册中心
  - models_dev_client.py      # 新建：Models.dev API 客户端
  
src/codeharness/infrastructure/
  - cache.py                  # 新建：能力缓存管理
```

**任务**:
1. ✅ Models.dev API 客户端
   - 请求 `https://models.dev/api.json`
   - 60 秒超时，网络失败使用旧缓存
   - JSON 格式验证

2. ✅ 缓存机制
   - 文件路径: `~/.codeharness/models_dev_cache.json`
   - 包含时间戳和原始 JSON
   - 24 小时过期检查（启动时 / 配置页面打开时）
   - 原子写入（临时文件 + 重命名）

3. ✅ 能力解析
   - 按 `provider_id:model_id` 精确匹配
   - 解析 `reasoning_options` 数组
   - 过滤规则：
     - `type: effort` → 保留 `values` 中的等级
     - `type: toggle` → 生成 `on` / `off` 选项（仅当 Adapter 支持）
     - `type: budget_tokens` → 忽略
     - 未知 type → 忽略

4. ✅ Model Registry
   - 加载 Models.dev 缓存
   - 合并用户配置覆盖
   - 校验 Adapter 能力
   - 生成统一 `ModelInfo` 结构

**验收标准**:
- [ ] 首次启动能下载并缓存 Models.dev 数据
- [ ] 网络失败时使用旧缓存，不阻塞启动
- [ ] 缓存超过 24 小时时自动刷新
- [ ] 解析后的能力数据符合 `ModelInfo` 契约
- [ ] 用户覆盖配置能正确替换 Models.dev 数据

#### Phase 2: 配置系统增强

**目标**: 支持用户覆盖模型能力

**修改文件**:
```
src/codeharness/infrastructure/config.py
  - ModelConfig 增加 capability_overrides
```

**新增配置**:
```python
class ModelCapabilityOverride(BaseModel):
    """用户覆盖的模型能力"""
    provider_id: str
    model_id: str
    reasoning_options: list[str] | None  # None = 禁用强度控制，[] = 禁用，["low", "high"] = 启用指定等级
    default_reasoning: str | None = None

class ModelConfig(BaseSettings):
    # 现有字段...
    capability_overrides: list[ModelCapabilityOverride] = Field(default_factory=list)
```

**环境变量示例**:
```bash
# 覆盖 openai:gpt-4o 的强度选项
CODEHARNESS_MODEL__CAPABILITY_OVERRIDES='[{"provider_id":"openai","model_id":"gpt-4o","reasoning_options":["low","medium","high"]}]'

# 禁用 openai:o1-preview 的强度控制
CODEHARNESS_MODEL__CAPABILITY_OVERRIDES='[{"provider_id":"openai","model_id":"o1-preview","reasoning_options":null}]'
```

**验收标准**:
- [ ] 用户配置能覆盖 Models.dev 数据
- [ ] `reasoning_options: null` 隐藏强度选择器
- [ ] `reasoning_options: []` 显示但无可选项
- [ ] 配置错误时有清晰的验证错误提示

#### Phase 3: API 层改造

**目标**: 提供符合设计文档的模型选项接口

**修改文件**:
```
src/codeharness/api/agent_runs.py
  - 修改 get_model_options() 使用 Model Registry
  - 返回结构改为 ModelInfo 格式
```

**新接口契约**:
```typescript
GET /api/model-options
Response: {
  models: [
    {
      id: "gpt-4o",
      provider_id: "openai",
      display_name: "GPT-4o",
      reasoning?: {
        options: [
          { id: "low", label: "Low" },
          { id: "medium", label: "Medium" },
          { id: "high", label: "High" }
        ],
        default_option?: "medium"
      }
    }
  ],
  default_model: "gpt-4o"
}
```

**兼容性**:
- 保持现有 `model_id` 和 `reasoning_effort` 请求字段
- 新增 `reasoning_effort: null` 表示显式选择 Default
- 后端拒绝不在 `options` 中的值

**验收标准**:
- [ ] `/api/model-options` 返回 Models.dev 解析后的能力
- [ ] 无能力数据的模型不显示 `reasoning` 字段
- [ ] 后端拒绝非法的 `reasoning_effort` 值
- [ ] `reasoning_effort: null` 清除偏好，使用厂商默认

#### Phase 4: 前端改造

**目标**: 动态渲染强度选择器，支持 Default 选项

**修改文件**:
```
web/src/components/ChatContainer.tsx
  - 根据 reasoning.options 动态渲染
  - 添加 "Default" 选项（如果适配器允许省略）
  - 切换模型时恢复该模型上一次的选择
```

**交互逻辑**:
1. **首次加载**: 使用 `default_option`，否则显示 "Default"
2. **切换模型**: 恢复该模型上一次的选择，无历史则用默认值
3. **历史失效**: 上次选择的等级不在新 options 中时，清除并回到默认
4. **无可调选项**: 隐藏强度选择器
5. **仅开关**: 显示 "On" / "Off" 选项

**UI 设计**:
```
[gpt-4o ▼] [Medium ▼]
              ├─ Default
              ├─ Low
              ├─ Medium
              └─ High
```

**验收标准**:
- [ ] 有 `reasoning.options` 的模型显示强度选择器
- [ ] 无 `reasoning` 的模型隐藏强度选择器
- [ ] 切换模型时正确恢复/重置强度选择
- [ ] "Default" 选项发送 `reasoning_effort: null`
- [ ] 选择保存在浏览器本地（按模型 ID 分别存储）

#### Phase 5: Adapter 能力声明

**目标**: 让 Adapter 声明支持的控制方式

**修改文件**:
```
src/codeharness/agent/model.py
  - ModelProvider 协议增加 supported_reasoning_controls()

src/codeharness/agent/openai_provider.py
  - 实现 supported_reasoning_controls()
```

**接口设计**:
```python
class ModelProvider(Protocol):
    def supported_reasoning_controls(self) -> set[str]:
        """返回支持的控制方式: {"effort", "toggle"}"""
        ...
```

**OpenAI 实现**:
```python
class OpenAIProvider:
    def supported_reasoning_controls(self) -> set[str]:
        # OpenAI Chat Completions 仅支持 effort
        return {"effort"}
```

**验收标准**:
- [ ] Models.dev 声明 `type: toggle` 但 Adapter 只支持 `effort` 时，不暴露 toggle 选项
- [ ] Models.dev 声明 `type: effort` 且 Adapter 支持，正确暴露等级选项
- [ ] 未来扩展其他 Provider（Anthropic, Gemini）时能正确声明能力

## 时间估算

- Phase 1: Models.dev 接入 - **2 天**
- Phase 2: 配置系统增强 - **0.5 天**
- Phase 3: API 层改造 - **0.5 天**
- Phase 4: 前端改造 - **1 天**
- Phase 5: Adapter 能力声明 - **0.5 天**
- 测试与验收 - **1 天**

**总计**: **5-6 天**

## 测试计划

### 单元测试
- [ ] Models.dev 客户端：网络成功、失败、超时
- [ ] 缓存管理：读取、写入、过期检查、原子替换
- [ ] 能力解析：各种 `reasoning_options` 类型
- [ ] 配置覆盖：优先级、验证、错误处理
- [ ] Model Registry：能力合并、Adapter 校验

### 集成测试
- [ ] API `/api/model-options` 返回正确的能力数据
- [ ] 请求验证：合法/非法 `reasoning_effort`
- [ ] Run 配置快照：创建、恢复时参数正确
- [ ] 前端选择器：动态渲染、切换模型、保存偏好

### E2E 测试
- [ ] 首次启动下载 Models.dev 数据
- [ ] 网络失败使用旧缓存
- [ ] 配置覆盖生效
- [ ] 前端选择、后端验证、模型调用全流程
- [ ] 恢复 Run 时强度参数正确沿用

## 兼容性

### 向后兼容
- 现有配置文件（`ModelConfig.choices`）继续工作
- 未配置 Models.dev 时回退到现有硬编码逻辑
- 现有 API 请求格式不变

### 迁移路径
1. **V0.1**: 使用配置文件硬编码（当前）
2. **V0.2**: 新增 Models.dev 接入，配置文件优先
3. **V0.3**: 配置文件标记为 deprecated，推荐使用 Models.dev + 覆盖

## 风险与缓解

| 风险 | 影响 | 缓解措施 |
|------|------|---------|
| Models.dev API 变更 | 能力数据解析失败 | 版本检查 + 格式校验 + 旧缓存兜底 |
| 网络不可达 | 首次启动无法获取数据 | 旧缓存 + 配置文件兜底 |
| 缓存损坏 | 启动失败 | 格式验证 + 自动删除损坏缓存 |
| 厂商参数不兼容 | 模型调用失败 | 后端参数验证 + 清晰错误提示 |
| 用户配置错误 | 配置加载失败 | Pydantic 验证 + 详细错误信息 |

## 未来扩展

### V0.3+ 可能的增强
- [ ] Provider 官方 API 查询（OpenAI, Anthropic 官方能力接口）
- [ ] 自定义中转服务的能力映射配置
- [ ] 模型别名系统（允许用户自定义模型显示名称）
- [ ] 思考强度的性能/成本估算提示
- [ ] 模型能力的本地缓存过期策略配置

### 不实现的功能（明确边界）
- ❌ 自动探测模型能力（需要实际调用测试）
- ❌ 动态预算分配（需要上下文管理系统）
- ❌ 自动强度调整（需要任务复杂度评估）
- ❌ 通用 Variant 系统（参考 OpenCode，当前不需要）
