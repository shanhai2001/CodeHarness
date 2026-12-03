# 上下文工程总体设计

## 分层与数据流
```mermaid
flowchart TD
 R[Agent Runtime] --> B[ContextBuilder]
 B --> P[ContextProvider: system/project/history/memory]
 P --> T[TokenBudget]
 T --> F{可容纳?}
 F -->|是| M[ModelProvider]
 F -->|否| C[CompactionStrategy]
 C --> T
 R --> J[Tool journal / checkpoint]
 P --> MM[MemoryManager + Policy]
 MM --> A[Mem0 adapter]
 A --> V[Milvus Lite]
```
Context 不直接执行工具或授权；Runtime 组织模型循环和 checkpoint，Workspace 管理实际文件搜索；Hook 仅捕获现有事件，不扩展任意脚本能力。新增依赖经 bootstrap 注入，框架类型不得泄漏至公共契约。

## 建议目录（核对实际 V0.1 后映射，不强制搬迁）
```text
src/codeharness/context/
  builder.py
  tokens/{counter,budget}.py
  compaction/{strategy,summary}.py
  memory/{contracts,schemas,policy,manager,provider}.py
  memory/adapters/mem0.py
src/codeharness/workspace/   # 复用现有 SearchEngine
src/codeharness/infrastructure/ # 按需增加摘要持久化及依赖组装
```
不提前创建空模块；不把目录名当成接口兼容保证。

## 契约增量（伪签名，非 SDK）
| 对象 | 输入 / 输出 / 约束 |
|---|---|
| TokenCounter.count | 完整 ModelRequest + ModelCapabilities -> TokenEstimate(total, method, margin, breakdown)；无 I/O 或有界本地计算 |
| BudgetPlanner.plan | mandatory / optional ContextItem、输出预留 -> BudgetPlan(selected, omitted, estimate, needs_compaction) |
| CompactionStrategy.compact | immutable snapshot + budget + cancel -> SummaryCandidate 或 typed failure；不执行工具 |
| SummaryRepository | get(session,revision), save(candidate,expected_revision), list；CAS，禁止覆盖原历史 |
| MemoryProvider.provide | 现有 ContextRequest -> ContextItem 列表；只读，标记来源、信任与 scope |
| MemoryManager | search/add/update/delete/history；显式用户授权上下文，所有 I/O 有界、可取消或报告未完成 |

## 上下文优先级
强制系统/安全策略、当前用户请求、未解决交互和调用结果、任务关键状态为必需；最近完整消息组、验证过的摘要、项目规范按实际信任等级装入；可选历史、记忆和检索片段按相关性和预算裁剪。项目文件与记忆不得升为系统指令；不删除工具定义中仍可被调用的必要 schema，若动态缩减必须同步工具 allowlist 和模型请求。所有保留/遗漏信息可追踪 ID，日志不保存完整内容。

## 执行时序
每次模型调用前构造完整请求并预算；需要压缩时进入单独安全节点，成功后重新构造请求。若 tool call 尚未配对或处于待审批状态，不压缩该组；恢复时沿用持久化状态，不重放副作用。检索在 run 开始按需执行，同一 run 可缓存授权范围内结果；用户修改 scope 或配置时失效。默认任务完成后只产生候选或用户批准记忆；无常驻后台进程。

## 非功能约束
所有模型调用（含摘要和记忆提取）计入 run 总时间、费用和调用预算；不在数据库事务中等待模型；取消不得产生新的写入；SDK 若不可取消则标明在途，隔离其结果且不得将操作声称已停止。跨库一致性依赖核对，不承诺 exactly-once。
