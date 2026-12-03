# V1 → V2 简化对比

## 文档数量变化

| 版本 | 文档数量 | 说明 |
|------|---------|------|
| V1 | 125 个 Markdown 文件 | 包含大量细节和未来规划 |
| V2 | 10 个核心文档 | 聚焦当前需求和可验证设计 |

**简化率：92%**

---

## 主要简化内容

### 1. 移除过度的实现细节

**V1 问题**：
- P1-03~P1-09 包含大量 macOS 特定系统调用细节
- 文件操作描述到 `renameatx_np`、`CLONE_RESOLVE_BENEATH` 等内核 API
- 审计系统包含事件 ID、摘要、调用 ID 等复杂机制

**V2 简化**：
```python
# V2: 简单的接口定义
async def write_file(path: str, content: str, expected_hash: str | None)
```
- 只定义"做什么"，不规定"怎么做"
- 实现细节留给开发时决定
- 平台差异在实现层处理

---

### 2. 删除未验证的未来规划

**V1 问题**：
- V0.1 到 V0.9 的详细分阶段规划（9 个阶段）
- 每个阶段都有详细的工作包、验收标准、Agent 指令
- 大量功能可能永远不会实现

**V2 简化**：
- 只保留 V0.1 实施计划
- 后续版本只列方向，不做详细设计
- 避免维护过时的远期文档

---

### 3. 精简安全规范

**V1 问题（security.md 500+ 行）**：
```
P1-03 新文件创建边界（开发中）
macOS 从私有临时文件描述符使用原子克隆创建新文件；
嵌套路径要求先实测内核支持 CLONE_RESOLVE_BENEATH 和 
CLONE_NOFOLLOW_ANY，目标已存在则拒绝...
```

**V2 简化（200 行）**：
```python
# 简单明确的原则
1. 路径必须在工作目录内
2. 写入需要预期版本
3. 命令需要授权
```
- 聚焦安全原则，不深入实现细节
- 具体的文件系统操作在开发时验证

---

### 4. 简化契约定义

**V1 问题（contracts.md 800+ 行）**：
- Python 伪代码混合语义说明
- 大量 P1-XX 的增量描述
- 工具、Hook、Context、审计混在一起

```python
# V1 示例
P1-04 调用准备将参数按固定工具版本严格校验并规范化为
不可变 JSON，记录 SHA-256 摘要；准备不代表已授权。
进程内授权绑定调用、run、workspace、工具名称、版本和
参数摘要，令牌有有效期且只能原子消费一次...
```

**V2 简化（interfaces.md 300 行）**：
```python
# 清晰的 Protocol 定义
class Tool(Protocol):
    def definition(self) -> ToolDefinition: ...
    async def execute(self, args: dict, context: ToolContext) -> ToolResult: ...
```
- 使用标准 Python Protocol
- 接口清晰，职责明确
- 实现细节不在契约中

---

### 5. 合并重复内容

**V1 问题**：
- `contracts.md`、`module_details.md`、`runtime.md` 有大量重复
- ADR 散落在多个文件
- 设计、进度、知识文档混杂

**V2 整合**：
```
architecture/
  - overview.md      # 整体架构（原 3 个文件合并）
  - interfaces.md    # 核心接口（原 contracts + module_details）
  - decisions.md     # 所有 ADR

design/
  - agent-runtime.md # Agent 运行时（原 runtime.md 精简）
  - workspace.md     # 工具和工作空间
  - persistence.md   # 数据持久化
  - security.md      # 安全模型（大幅精简）
```

---

### 6. 移除过度的流程描述

**V1 问题**：
```
P1-09 ContextProvider 仅在 context_snapshot 为 None 时调用，
结果快照持久化并在恢复时复用，不重复调用 providers。
结果须经数据守卫审查，拒绝已知凭据和敏感字段模式。
RuntimeRunner 要求 context_providers 非空时必须提供 
context_data_guard（同步 bool 函数）...
```

**V2 简化**：
```python
# 简单的接口
class ContextBuilder(Protocol):
    async def build(self, request: ContextRequest) -> ModelRequest:
        """构建模型请求"""
```
- 只定义做什么，不规定实现细节
- 守卫、快照等机制在实现时决定

---

### 7. 删除过早的扩展设计

**V1 问题（future_extensions.md）**：
- Compaction、Memory、Skill、MCP、Multi-Agent、Workflow...
- 每个都有详细的"未来需要新增的设计"
- 大部分可能不会实现

**V2 简化**：
- 只在 roadmap 中简单列出方向
- 不设计未确认的功能
- 保留扩展点，但不提前实现

---

## 保留的核心内容

V2 保留了以下核心设计：

✅ **架构决策** - LangGraph、五层架构、SQLite 等关键选择  
✅ **接口定义** - 核心的 Protocol 和数据结构  
✅ **执行流程** - Agent 循环、工具执行、恢复机制  
✅ **安全原则** - 权限模式、路径验证、版本检查  
✅ **数据模型** - 数据库 schema 和 Repository  
✅ **V0.1 计划** - 可执行的实施路径  

---

## 简化原则

1. **需求驱动** - 只设计已确认需要的功能
2. **接口优先** - 定义"做什么"，不规定"怎么做"
3. **可验证性** - 每个设计点都能被测试
4. **简单明确** - 优先选择简单方案
5. **避免猜测** - 不预设未来可能不需要的功能

---

## 对开发的影响

### 更容易理解
- 10 个文档 vs 125 个文档
- 清晰的阅读路径
- 避免信息过载

### 更灵活的实现
- 不被过度具体的规范束缚
- 可以根据实际情况调整
- 鼓励更好的解决方案

### 更少的维护负担
- 文档与代码保持同步更容易
- 不需要维护未实现的功能文档
- ADR 记录真实决策，不是猜测

---

## 建议

1. **开发时**：从 V2 文档开始，理解核心设计
2. **遇到问题**：可以参考 V1 中的详细讨论（作为参考，不是强制）
3. **新决策**：记录到 V2 的 ADR 中
4. **文档更新**：保持 V2 与代码同步，V1 作为历史归档

---

## 总结

V2 是对 V1 的**战略性简化**：

- **从 125 个文件精简到 10 个核心文档**
- **从实现细节回归设计原则**
- **从未来规划聚焦当前需求**
- **从复杂机制回到简单接口**

这使设计更**清晰、可维护、易于实施**。
