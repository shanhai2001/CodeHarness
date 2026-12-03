# V0.2 - 上下文工程与长期记忆

## 目标

在 V0.1 基础上增加：
- Token 预算管理
- 自动上下文压缩
- 长期记忆（Mem0 + Milvus Lite）
- 代码检索增强

## 核心功能

### 1. Token 预算管理
**目标**：精确控制上下文大小，避免超限

- 实现 `TokenCounter` - 估算消息和工具的 token 数
- 实现 `BudgetPlanner` - 分配预算给系统提示、历史、工具等
- 支持硬预算限制（超限报错，不静默截断）

### 2. 上下文压缩
**目标**：长对话时自动压缩旧内容

- 触发条件：达到预算阈值（如 70%）
- 压缩策略：
  - 保留最近 N 轮对话
  - 旧内容生成摘要
  - 保持工具调用/结果配对
- 持久化压缩点，恢复时复用

### 3. 长期记忆
**目标**：跨会话记住项目知识和经验

**技术栈**：
- Mem0 OSS - 记忆管理
- Milvus Lite - 向量存储（本地文件）
- 用户配置的 Embedding 模型

**核心能力**：
- 检索相关记忆并注入上下文
- 任务完成后提取候选记忆
- 用户审批后写入可信库
- 支持更新、删除、查询

**安全要求**：
- 记忆必须隔离（workspace/session 级别）
- 自动提取的内容进入"候选区"，不直接写入可信库
- 敏感信息（密钥、凭据）不能进入记忆
- 用户可以查看、编辑、删除记忆

### 4. 代码检索
**目标**：快速定位相关代码

- 增强现有 `grep` 工具
- 可选：基于向量的语义检索
- 受资源和预算限制

## 数据模型

### memories 表
```sql
CREATE TABLE memories (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    type TEXT NOT NULL,  -- semantic, procedural, preference
    content TEXT NOT NULL,
    source TEXT,
    status TEXT NOT NULL,  -- candidate, verified
    created_at TEXT NOT NULL,
    FOREIGN KEY (workspace_id) REFERENCES workspaces(id)
);
```

### context_snapshots 表
```sql
CREATE TABLE context_snapshots (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    snapshot_data TEXT NOT NULL,  -- JSON
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES runs(id)
);
```

## 接口扩展

### MemoryProvider
```python
class MemoryProvider(ContextProvider):
    async def search(
        self,
        query: str,
        workspace_id: str,
        limit: int = 5
    ) -> list[Memory]:
        """搜索相关记忆"""
        ...
    
    async def add(
        self,
        memory: Memory,
        status: str = "candidate"
    ) -> str:
        """添加记忆（候选或已验证）"""
        ...
```

### CompactionStrategy
```python
class CompactionStrategy(Protocol):
    def should_compact(self, state: AgentState) -> bool:
        """判断是否需要压缩"""
        ...
    
    async def compact(
        self,
        messages: list[Message]
    ) -> CompactionResult:
        """压缩消息历史"""
        ...
```

## 实施计划（10 个工作包）

| ID | 任务 | 前置 | 交付 |
|---|---|---|---|
| P2-01 | 基线验证 | V0.1 | 确认 V0.1 完成，冻结评估标准 |
| P2-02 | Token 预算 | P2-01 | TokenCounter, BudgetPlanner |
| P2-03 | 上下文压缩 | P2-02 | 压缩策略、持久化、恢复 |
| P2-04 | Embedding 实验 | P2-01 | 选择 Embedding 模型 |
| P2-05 | Mem0 + Milvus PoC | P2-04 | 验证技术栈可行性 |
| P2-06 | 记忆核心功能 | P2-05 | CRUD、adapter、schema |
| P2-07 | 记忆安全策略 | P2-06 | 隔离、脱敏、候选/可信分离 |
| P2-08 | 记忆集成 | P2-03, P2-07 | MemoryProvider、CLI 命令 |
| P2-09 | 代码检索 | P2-02, P2-08 | 增强检索能力 |
| P2-10 | 系统验证 | P2-03, P2-08, P2-09 | 完整测试和验收 |

**总计：约 6-8 周**

## 验收标准

### 必须通过
- [ ] Token 预算准确，超限时明确报错
- [ ] 长对话自动压缩，恢复后正确继续
- [ ] 记忆隔离正确，无跨 workspace 泄露
- [ ] 敏感信息不进入记忆库
- [ ] 候选和可信记忆分离
- [ ] 长任务（50+ 轮对话）正常工作
- [ ] 跨会话记忆检索有效

### 性能目标
- Token 估算误差 < 10%
- 压缩后历史减少 > 60%
- 记忆检索延迟 < 500ms
- 记忆存储 < 100MB（1000 条记忆）

## 配置示例

```yaml
context:
  max_tokens: 100000
  compaction:
    enabled: true
    threshold: 0.7  # 70% 时触发
    keep_recent_turns: 10
  
memory:
  enabled: false  # 默认关闭，用户明确启用
  provider: mem0
  embedding:
    model: text-embedding-3-small
    dimensions: 1536
  vector_store:
    type: milvus_lite
    path: ~/.codeharness/memory/milvus.db
  scope: workspace  # workspace, session
```

## 技术风险

| 风险 | 影响 | 缓解 |
|------|------|------|
| Mem0 API 不稳定 | 高 | PoC 验证，锁定版本 |
| Milvus Lite 兼容性 | 中 | 测试多平台 |
| Embedding 成本 | 中 | 用户明确授权，提供本地选项 |
| 压缩损失信息 | 高 | 保留关键信息，测试验证 |

## 未来演进

V0.2 之后可以考虑：
- 自动记忆提取（当前需要用户审批）
- 记忆去重和合并
- 分层记忆（session < workspace < user）
- 记忆过期和清理策略
