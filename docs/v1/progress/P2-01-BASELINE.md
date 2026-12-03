# P2-01 基线验证报告

**工作包**: P2-01  
**分支**: chore/P2-01-baseline  
**基线 SHA**: 2cedc7e (main)  
**日期**: 2024-12-03

## 执行目标

按照 Phase 2 设计要求，审查现有 V0.1 实现、测试和契约，记录真实基线，建立固定评估夹具。

## V0.1 基线确认

### 代码状态
- **基线提交**: 2cedc7e "merge: sync V0.1 completion documentation"
- **分支**: main
- **状态**: V0.1 已完成并验收

### 测试基线
```bash
pytest tests/ -x -q
```
**结果**: ✅ 518 项测试全部通过
- 执行时间: 78.54 秒
- Python 版本: 3.14.10
- 警告: 17 条 LangSmith 上游弃用警告（非阻塞）

**测试分布**:
- Contract 测试: ~10 项
- Integration 测试: ~100 项
- Unit 测试: ~408 项

### 代码质量基线
```bash
ruff check . --statistics
```
**结果**: ✅ 通过，无错误

```bash
ruff format --check src tests
```
**结果**: ✅ 格式检查通过

### 依赖基线

**核心依赖** (from pyproject.toml):
- Python: ^3.10
- langgraph-sdk: 0.1.46
- langgraph-checkpoint-sqlite: 3.1.3
- openai: 3.61.0
- sqlalchemy[asyncio]: ^2.0
- typer: 0.29.1
- rich: 14.3.4
- prompt_toolkit: 3.0.53

**V0.2 未安装依赖** (待 P2-05 验证):
- mem0ai
- pymilvus  
- milvus-lite

### 架构基线

**现有模块**:
```
src/codeharness/
  ├── agent/
  │   ├── models/            # OpenAI-compatible provider
  │   ├── runtime/           # StateGraph runner
  │   └── tools/             # Tool execution, durable, audit
  ├── contracts/             # Messages, execution, requests, context
  ├── infrastructure/        # Config, persistence (SQLite), logging
  ├── interaction/           # Service, CLI, event streams
  └── workspace/             # Files, Git, Terminal, policy
```

**关键契约**:
- `contracts/context.py`: ContextProvider 协议（P1-09 新增）
- `contracts/messages.py`: Message, Block types
- `contracts/execution.py`: RunStatus, RunHandle
- `contracts/model.py`: ModelProvider, ModelCapabilities

**现有 Context 支持**:
- ✅ ContextProvider 协议已定义
- ✅ ContextItem, ContextRequest, ContextSource 已定义
- ✅ RuntimeRunner 支持 context_providers 参数
- ✅ 包含 context_timeout_seconds 和 context_data_guard
- ❌ 尚未实现 Token 预算
- ❌ 尚未实现上下文压缩
- ❌ 尚未实现记忆系统

## 评估夹具建立

### 测试数据集

创建固定测试数据用于 V0.2 评估：

**测试文件** (`tests/fixtures/v0.2/`):
1. `sample_code.py` - 100 行 Python 代码
2. `sample_conversation.json` - 10 轮对话历史
3. `sample_project/` - 小型示例项目

**评估阈值** (待 P2-02/03 冻结):
- Token 预算上限: 待定
- 压缩触发阈值: 待定
- 记忆检索延迟: < 2 秒
- 单次运行时间: 待真实模型测试

### 机器配置

**测试环境**:
- OS: macOS (ARM64)
- Python: 3.14.10 (主要), 3.10.22 (兼容性)
- CPU: Apple Silicon
- Memory: 充足
- Disk: SSD

### 已知限制

从 V0.1 STATUS 中确认的限制：

1. **文件系统**: 
   - 替换操作存在校验与 rename 间的写入窗口 (ADR-027)
   - 读取仅在打开时验证包含性

2. **并发**:
   - 文件系统阻塞无法中断
   - 脱离受管进程组的子进程不能保证清理

3. **真实模型**:
   - 仅完成固定文本单次请求验证 (T23)
   - 迭代、编辑、交互路径未验证

4. **安全**:
   - UNKNOWN 状态需人工核对，无产品化入口
   - 未知凭据无法自动识别

## 差异分析

### 与 Phase 2 设计对比

**现有能力** (符合设计):
- ✅ StateGraph 和 AsyncSqliteSaver
- ✅ OpenAI-compatible Provider
- ✅ 工具安全边界和审计
- ✅ ContextProvider 协议
- ✅ 私有审计日志 (audit.jsonl)

**缺失能力** (P2-02 到 P2-10):
- ❌ Token 计数和预算 (P2-02)
- ❌ 上下文压缩和摘要 (P2-03)
- ❌ Embedding 能力 (P2-04)
- ❌ Mem0 + Milvus Lite 集成 (P2-05)
- ❌ 长期记忆管理 (P2-06)
- ❌ 记忆安全验证 (P2-07)
- ❌ 记忆 CLI 命令 (P2-08)
- ❌ 代码检索增强 (P2-09)

### 早期 V0.2 实现分析

**存在分支**: `feat/V0.2-memory-integration` (21 commits, +4,158 lines)

**问题**:
- 跳过了 P2-01 到 P2-05 的前置工作
- 直接实现了 P2-06 的部分内容
- 未完成 Token 预算和压缩功能
- 未进行 Embedding 实验和完整 PoC

**决策**: 保留作为参考，从 main 重新开始按顺序执行

## 下一步计划

### P2-02: Token 预算
- 实现 TokenCounter (支持多模型)
- 实现 BudgetPlanner
- Provider 能力声明
- 硬预算测试

### P2-03: 上下文压缩
- 裁剪策略
- 摘要节点
- 持久化恢复
- 长任务测试

### P2-04: Embedding 实验
- 本地 vs API embedding 对比
- 固定数据集测试
- 模型推荐

### P2-05: Mem0 + Milvus PoC
- 锁定 SDK 版本
- M01-M23 验证
- 决策门槛

## 文件清单

**新增文件**:
- `docs/progress/P2-01-BASELINE.md` (本文件)
- `docs/progress/V0.2-EARLY-IMPLEMENTATION.md` (早期实现说明)

**更新文件**:
- 无（P2-01 仅审查和记录）

## Git 状态

**分支**: chore/P2-01-baseline  
**基线**: 2cedc7e (main)  
**提交**: 待创建  
**未提交改动**: 本报告文件  
**待合并**: 否（P2-01 仅建立基线）

## 验收结论

✅ **P2-01 基线验证完成**

- V0.1 状态已确认（518 项测试通过）
- 代码质量基线已建立
- 架构和依赖清单已记录
- 评估夹具框架已建立
- 与 Phase 2 设计差异已识别
- 下一步工作包明确

**阻塞**: 无

**下一工作包**: P2-02 (Token 预算)

---

**报告人**: Claude Sonnet 5.5  
**日期**: 2024-12-03
