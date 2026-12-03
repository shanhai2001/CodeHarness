# 架构决策记录

记录关键的架构决策及其理由。

## ADR-001: 使用 LangGraph 作为 Agent 框架

**日期**: 2024-01
**状态**: 已确认

### 背景
需要一个支持检查点和中断恢复的 Agent 执行框架。

### 决策
使用 LangGraph StateGraph 实现 Agent 循环。

### 理由
- 原生支持 checkpoint 持久化
- 支持 interrupt 机制（用于 ask_user）
- 可以自定义节点逻辑
- 社区活跃，文档完善

### 代价
- 需要适配 LangGraph 的状态模型
- 某些高级功能（如并行工具执行）需要自己实现
- 框架更新可能需要适配

### 重新评估条件
如果 LangGraph 无法满足核心需求（恢复、中断），考虑自研或其他框架。

---

## ADR-002: 五层架构

**日期**: 2024-01
**状态**: 已确认

### 决策
采用 Interaction / Agent / Context / Workspace / Infrastructure 五层架构。

### 理由
- **职责分离**：每层有明确的单一职责
- **可测试性**：层与层通过接口隔离，易于 mock
- **可扩展性**：新增功能时知道在哪一层添加

### 代价
- 增加抽象层级，代码量稍多
- 需要维护层间接口

### 替代方案
- 扁平结构：所有逻辑混在一起，难以维护
- 更多层级（如 7 层）：过度设计，当前规模不需要

---

## ADR-003: CLI 独立运行

**日期**: 2024-01
**状态**: 已确认

### 决策
CLI 不依赖 Web 服务或常驻进程，独立运行。

### 理由
- **简单部署**：用户直接运行即可
- **低资源占用**：不需要后台服务
- **开发优先**：先验证核心价值

### 代价
- 多客户端协同需要后续服务化
- 进程退出后无法继续执行（除非在等待点）

### 未来演进
V0.4 可引入可选的常驻服务，支持 Web 和多客户端。

---

## ADR-004: SQLite 持久化

**日期**: 2024-01
**状态**: 已确认

### 决策
使用 SQLite 作为数据存储，分离应用数据库和 checkpoint 数据库。

### 理由
- **零配置**：无需安装额外服务
- **足够能力**：单机场景性能足够
- **事务支持**：ACID 保证

### 代价
- 单写入者限制（通过进程锁缓解）
- 多机部署需要切换到 PostgreSQL

### 重新评估条件
如果需要支持分布式部署，迁移到 PostgreSQL。

---

## ADR-005: 统一工具执行入口

**日期**: 2024-01
**状态**: 已确认

### 决策
所有工具调用必须经过 ToolExecutor，统一进行验证、授权、审计。

### 理由
- **安全保证**：集中实施安全策略
- **可审计性**：所有操作有记录
- **一致性**：所有工具遵循相同流程

### 实现要点
```
ToolExecutor.execute():
  1. 验证参数 schema
  2. 检查权限策略
  3. 询问用户（如需要）
  4. 记录开始
  5. 执行工具
  6. 记录结果
```

---

## ADR-006: 三级权限模式

**日期**: 2024-01
**状态**: 已确认

### 决策
提供三种权限模式：
- `read-only`（默认）
- `workspace-write`
- `trusted`

### 理由
- **安全默认**：默认只读，降低风险
- **渐进授权**：用户根据需求逐级开放权限
- **明确边界**：每个模式的能力清晰

### 权限矩阵

| 操作 | read-only | workspace-write | trusted |
|------|-----------|-----------------|---------|
| read_file | ✓ | ✓ | ✓ |
| list_files | ✓ | ✓ | ✓ |
| grep | ✓ | ✓ | ✓ |
| write_file | ✗ | ✓ | ✓ |
| edit_file | ✗ | ✓ | ✓ |
| run_shell | ✗ | ✗ | ✓（需配置） |

---

## ADR-007: 写入需要预期版本

**日期**: 2024-01
**状态**: 已确认

### 决策
文件写入操作（write_file, edit_file）必须提供预期文件哈希。

### 理由
- **防止覆盖**：避免覆盖用户的并发修改
- **明确意图**：Agent 必须先读取才能写入
- **可恢复性**：冲突时停止，不会丢失数据

### 实现
```python
# 新建文件：expected_hash = None
await workspace.write_file("new.txt", "content", expected_hash=None)

# 覆盖已有文件：必须提供 hash
content = await workspace.read_file("old.txt")
# ... 修改 content ...
await workspace.write_file("old.txt", new_content, expected_hash=content.hash)
```

### 代价
- Agent 需要先读取文件才能写入（增加一次调用）
- 外部修改会导致写入失败（但这正是我们想要的）

---

## ADR-008: 串行工具执行

**日期**: 2024-01
**状态**: 已确认（V0.1）

### 决策
V0.1 串行执行工具调用，不支持并行。

### 理由
- **简化实现**：避免并发控制复杂度
- **易于调试**：执行顺序确定
- **满足需求**：大多数任务不需要并行

### 执行顺序
模型返回多个工具调用时，按数组顺序依次执行。

### 未来演进
V0.6 可支持并行执行（需要声明资源冲突规则）。

---

## ADR-009: 检查点与工具记录双保险

**日期**: 2024-01
**状态**: 已确认

### 决策
同时使用 LangGraph checkpoint 和应用层 tool_executions 表记录工具执行。

### 理由
- **状态恢复**：checkpoint 用于恢复 Agent 状态
- **副作用追踪**：tool_executions 记录实际操作
- **冲突检测**：恢复时对比两者，检测不一致

### 记录时机
```
工具执行前 → tool_executions: PREPARED
工具开始   → tool_executions: RUNNING
工具完成   → tool_executions: SUCCEEDED/FAILED
            + checkpoint 保存
```

### 恢复逻辑
```
if checkpoint 存在 and tool_executions = SUCCEEDED:
    复用结果，不重新执行
elif tool_executions = RUNNING:
    状态未知，停止恢复，需要人工确认
else:
    重新执行
```

---

## ADR-010: 数据存储在用户目录

**日期**: 2024-01
**状态**: 已确认

### 决策
默认数据存储在 `~/.codeharness/`，不写入项目目录。

### 理由
- **不污染项目**：避免 git 仓库中出现 Agent 数据
- **跨项目共享**：同一用户的所有项目共享配置
- **权限简单**：用户目录天然拥有写权限

### 目录结构
```
~/.codeharness/
├── config.yaml          # 全局配置
├── workspaces/          # 各工作空间数据
│   └── <workspace_id>/
│       ├── app.db       # 应用数据
│       ├── checkpoints.db  # LangGraph 状态
│       └── audit.jsonl  # 审计日志
└── models/              # 模型配置和缓存
```

### 项目级配置
如果用户需要项目级配置，可在项目根目录创建 `.codeharness.yaml`（需明确选择）。

---

## ADR-011: OpenAI SDK 适配

**日期**: 2024-01
**状态**: 已确认

### 决策
使用 OpenAI Python SDK 实现 ModelProvider，支持 OpenAI-compatible 端点。

### 理由
- **广泛兼容**：大多数模型提供商兼容 OpenAI API
- **流式支持**：SDK 有完善的流式支持
- **社区成熟**：文档和示例丰富

### 支持的模型
- OpenAI（GPT-4, GPT-3.5）
- Anthropic（通过代理）
- 本地模型（Ollama, LM Studio）
- 其他兼容 OpenAI API 的服务

### 配置示例
```yaml
models:
  default:
    provider: openai
    model: gpt-4
    api_key: ${OPENAI_API_KEY}
    base_url: https://api.openai.com/v1  # 可选
```

---

## 决策原则

做架构决策时遵循以下原则：

1. **简单优先** - 优先选择简单方案，除非有充分理由
2. **可验证** - 决策要能通过测试或实验验证
3. **可逆性** - 优先选择可逆的决策，降低风险
4. **需求驱动** - 基于实际需求，不过度设计
5. **记录理由** - 记录决策背景和权衡，便于未来重新评估
