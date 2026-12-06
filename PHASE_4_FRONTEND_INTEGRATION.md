# Phase 4: 前端改造实施清单

## 目标

更新前端代码以适配新的 `/api/model-options` API 格式，实现动态强度选择器。

## 文件清单

### 需要修改的文件

1. **`web/src/types/index.ts`**
   - 更新 ModelOptions 类型定义
   - 添加新的 ReasoningOption 和 ReasoningConfig 类型

2. **`web/src/components/ChatContainer.tsx`**
   - 修改强度选择器渲染逻辑
   - 适配新的 API 响应格式
   - 添加 "Default" 选项支持

3. **`web/src/services/api.ts`** (如果存在)
   - 更新 getModelOptions 返回类型

## 详细实施步骤

### Step 1: 更新类型定义

**文件**: `web/src/types/index.ts`

```typescript
// 新增类型
export interface ReasoningOption {
  id: string;
  label: string;
}

export interface ReasoningConfig {
  options: ReasoningOption[];
  default_option?: string;
}

export interface ModelInfo {
  id: string;
  provider_id: string;
  display_name: string;
  reasoning?: ReasoningConfig;
}

// 更新 ModelOptions
export interface ModelOptions {
  default_model: string | null;
  models: ModelInfo[];  // 原来是 { id: string; reasoning_efforts: ReasoningEffort[] }[]
}
```

### Step 2: 更新 ChatContainer 组件

**文件**: `web/src/components/ChatContainer.tsx`

#### 2.1 更新状态管理

**原代码**（约第62-64行）：
```typescript
useEffect(() => {
  const allowed = modelOptions.data?.models.find((item) => item.id === model)?.reasoning_efforts;
  if (effort && (!allowed || !allowed.includes(effort))) setEffort('');
}, [model, effort, modelOptions.data]);
```

**新代码**：
```typescript
useEffect(() => {
  const modelInfo = modelOptions.data?.models.find((item) => item.id === model);
  const allowed = modelInfo?.reasoning?.options.map(opt => opt.id as ReasoningEffort);
  if (effort && (!allowed || !allowed.includes(effort))) setEffort('');
}, [model, effort, modelOptions.data]);
```

#### 2.2 更新强度选择器渲染

**原代码**（需查找强度选择器的渲染位置）：
```typescript
// 假设当前实现类似这样
{modelOptions.data?.models.find(m => m.id === model)?.reasoning_efforts.map(level => (
  <option key={level} value={level}>{level}</option>
))}
```

**新代码**：
```typescript
{(() => {
  const modelInfo = modelOptions.data?.models.find(m => m.id === model);
  if (!modelInfo?.reasoning) return null;
  
  return (
    <>
      <option value="">Default</option>
      {modelInfo.reasoning.options.map(opt => (
        <option key={opt.id} value={opt.id}>{opt.label}</option>
      ))}
    </>
  );
})()}
```

#### 2.3 处理 Default 选项

更新发送请求时的逻辑：

```typescript
// 发送请求时
const request = {
  // ... other fields
  reasoning_effort: effort === '' ? null : effort  // 空字符串转为 null 表示 Default
};
```

### Step 3: 测试前端集成

#### 3.1 启动前端开发服务器

```bash
cd web
npm run dev
```

#### 3.2 验证功能

测试清单：
- [ ] 模型选择器正确加载模型列表
- [ ] 有 reasoning 能力的模型显示强度选择器
- [ ] 无 reasoning 能力的模型隐藏强度选择器
- [ ] "Default" 选项显示在第一位
- [ ] 切换模型时正确恢复该模型的历史选择
- [ ] 选择 "Default" 时发送 `reasoning_effort: null`
- [ ] 选择具体等级时发送正确的 ID（如 "low", "medium", "high"）

#### 3.3 浏览器本地存储

实现模型选择的本地存储（可选优化）：

```typescript
// 保存选择
const saveModelPreference = (modelId: string, effort: string) => {
  const key = `model_preference_${modelId}`;
  localStorage.setItem(key, effort);
};

// 加载选择
const loadModelPreference = (modelId: string): string => {
  const key = `model_preference_${modelId}`;
  return localStorage.getItem(key) || '';
};

// 在切换模型时使用
useEffect(() => {
  if (model) {
    const saved = loadModelPreference(model);
    setEffort(saved as ReasoningEffort | '');
  }
}, [model]);
```

## 兼容性注意事项

1. **破坏性变更**
   - 新旧 API 格式不兼容
   - 必须同步更新前后端
   - 建议在同一个 PR/分支中完成

2. **降级处理**
   - 如果后端返回旧格式，前端应能检测并提示
   - 或者在前端添加适配层转换旧格式

3. **TypeScript 类型检查**
   - 所有类型变更应通过 `npm run type-check`
   - 修复所有类型错误

## 实施检查清单

- [ ] 更新 types/index.ts 中的类型定义
- [ ] 修改 ChatContainer.tsx 中的 API 数据访问
- [ ] 更新强度选择器渲染逻辑
- [ ] 添加 "Default" 选项支持
- [ ] 实现模型切换时的历史选择恢复
- [ ] 运行 `npm run lint` 确保无错误
- [ ] 运行 `npm run type-check` 确保类型正确
- [ ] 在浏览器中手动测试所有场景
- [ ] 验证网络请求格式正确

## 下一步：Phase 5

完成前端改造后，继续 Phase 5：Adapter 能力声明。

---

**预计时间**: 1 天
**当前状态**: 待实施
**阻塞项**: 无
