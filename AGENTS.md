# CodeHarness 开发约束

## 开始开发前

1. 阅读核心文档
   - `docs/V2/README.md` - 入口和导航
   - `docs/V2/requirements.md` - 产品需求
   - `docs/V2/architecture/overview.md` - 五层架构
   - `docs/V2/architecture/interfaces.md` - 核心接口
   - `docs/V2/architecture/decisions.md` - 架构决策
   - `docs/V2/phases/v0.1/README.md` - V0.1 实施计划

2. 确认工作包
   - 查看 `docs/progress/STATUS.md` 了解当前进度
   - 确认前置依赖已完成
   - 若实际代码与文档冲突，调查原因并记录

## 强制规则

### 架构约束
- **五层架构** - Interaction / Agent / Context / Workspace / Infrastructure
- **依赖方向** - 上层依赖下层，不能反向依赖
- **核心独立** - 核心不依赖 CLI、FastAPI 或 Web
- **框架隔离** - LangGraph/ORM 类型限制在适配边界

### 安全约束
- **统一工具执行** - 所有工具必须经过注册、校验、授权、执行、记录
- **不绕过 Workspace** - 禁止直接文件操作
- **审批非沙箱** - 明确告知用户审批不等于隔离
- **路径验证** - 所有路径必须在工作目录内
- **版本检查** - 写入前检查预期哈希

### 执行约束
- **中断安全** - interrupt 前不得产生不可重放的副作用
- **结果复用** - 已完成工具结果可复用
- **状态未知** - 不得盲目重试状态未知的操作
- **结构化事件** - 使用事件系统，不在核心使用 print/input

### 实现约束
- **按需实现** - 禁止空壳模块、虚假功能开关
- **不硬编码** - 禁止硬编码 API key、模型名称
- **明确语义** - 新接口必须定义失败、超时、取消、并发语义
- **测试验证** - 运行测试，报告实际结果，不编造成功

### 权限约束
- **仅修改相关文件** - 只改当前工作包的文件
- **不覆盖用户代码** - 识别并保护用户修改
- **不执行危险操作** - 不删除文件、不推送远端、不执行高风险命令
- **需要授权** - 破坏性操作需用户明确授权

## Git 分支管理（强制）

### 主分支保护
- **禁止直接在 main 开发** - main 是稳定分支
- **任务分支开发** - 每个任务创建独立分支
- **命名规范**：
  - `feat/<task>-<name>` - 功能（如 `feat/P1-02-infrastructure`）
  - `fix/<name>` - 修复
  - `refactor/<name>` - 重构
  - `test/<name>` - 测试
  - `docs/<name>` - 文档

### 开发流程
1. **开始前检查**
   ```bash
   git status --short --branch
   git branch --show-current
   git log -5 --oneline
   ```

2. **创建任务分支**
   ```bash
   git switch -c feat/P1-01-bootstrap main
   ```

3. **增量提交** - 完成独立功能后提交
   ```bash
   git add <specific-files>  # 不用 git add .
   git commit -m "feat(agent): add tool registry"
   ```

4. **任务完成** - 报告状态，等待用户确认合并
   - 分支名
   - 提交 SHA
   - 测试结果
   - 未提交改动
   - 遗留问题

### 提交规范
- 使用 Conventional Commits
- 格式：`<type>(<scope>): <description>`
- 示例：
  - `feat(agent): add tool registry`
  - `fix(runtime): prevent duplicate tool execution`
  - `docs(knowledge): record checkpoint recovery`

### 禁止操作（需授权）
- 合并到 main
- 推送到远端
- 删除分支
- rebase/reset --hard
- 修改历史

## 工程知识沉淀（强制）

### 进度管理
1. **开始前** - 读取 `docs/progress/STATUS.md`
2. **完成后** - 更新 STATUS：
   - 工作包
   - 已完成内容
   - 验证结果
   - 阻塞问题
   - 下一步

### 知识记录
- **何时记录**：
  - Bug 和陷阱
  - 复杂排查
  - 可靠实践
  - 技术调研

- **如何记录**：
  - 查重，避免重复
  - 记录现象、根因、方案、验证
  - 更新 `docs/knowledge/INDEX.md`
  - 与代码修复一起提交

- **架构决策** - 写 ADR 到 `docs/V2/architecture/decisions.md`

## 本地服务端口

- 后端：`http://127.0.0.1:8888`，优先执行 `codeharness-api --host 127.0.0.1 --port 8888`。
- API 文档：`http://127.0.0.1:8888/docs`，健康检查：`http://127.0.0.1:8888/health`。
- 前端是独立仓库，只通过 REST/SSE 连接后端；后端不依赖 Node.js 或前端构建产物。
- 端口占用时先确认现有进程，不要静默切换端口或停止无关服务。

## 多仓库边界

- 本仓库是后端，不包含 Web 前端源码或前端构建产物。
- 不通过跨仓库相对路径 import、修改 `sys.path` 或要求相邻仓库存在来完成构建和测试。
- 前端地址、CORS 和连接配置通过公开 API 契约协调；修改接口时同步通知前端仓库并更新 OpenAPI 快照。

## 技术基线（V0.1）

### 技术栈
- **语言** - Python 3.11+
- **Agent 框架** - LangGraph
- **数据库** - SQLite + SQLAlchemy 2.x + Alembic
- **模型** - OpenAI SDK（兼容协议）
- **验证** - Pydantic
- **测试** - pytest + pytest-asyncio

### 工具实现
- **read_file, list_files, grep** - 只读工具
- **write_file, edit_file** - 需要预期哈希
- **run_shell** - 默认禁用，需 trusted 模式
- **ask_user** - 中断等待用户

### 权限模式
- `read-only`（默认）
- `workspace-write`
- `trusted`（明确启用）

### 文件操作
- **唯一匹配** - edit_file 必须唯一匹配
- **版本冲突** - 哈希不匹配则拒绝
- **原子写入** - 临时文件 + 原子替换

### 命令执行
- **默认禁用** - run_shell 默认不可用
- **需要配置** - trusted 模式 + allow_shell
- **需要审批** - 未预授权的命令需用户确认
- **不是沙箱** - 明确告知用户风险

## 后续版本（参考）

### V0.2 - 上下文与记忆
- Token 预算管理
- 自动上下文压缩
- Mem0 + Milvus Lite 长期记忆
- **不在 V0.1 实现**

### V0.3 - 扩展能力
- Skill 系统
- MCP 客户端
- Hook 系统
- **不在 V0.1 实现**

### V0.4+ - 更多功能
参考 `docs/V2/ROADMAP.md`

## 测试要求

### 必须测试
- [ ] 路径越界被拒绝
- [ ] 版本冲突检测
- [ ] 权限模式正确限制
- [ ] 工具不重复执行
- [ ] 恢复后状态正确

### 测试覆盖
- 单元测试 > 80%
- 集成测试覆盖核心场景
- E2E 测试验证完整流程

### 测试报告
- 实际执行的测试
- 通过/失败情况
- 未验证的部分
- 不编造成功

## 命名约定（V1.4）

- **产品名** - CodeHarness
- **Python 包** - `codeharness`
- **CLI 命令** - `codeharness`
- **环境变量** - `CODEHARNESS_*`
- **Web 独立仓库** - `CodeHarness-Web`

## 常见错误（避免）

❌ **不要做**：
- 在 main 分支直接开发
- 使用 `git add .` 无差别暂存
- 实现空壳接口
- 硬编码 API key
- 绕过工具执行器
- 编造测试结果
- 把审批当沙箱
- 覆盖用户代码

✅ **应该做**：
- 创建任务分支
- 显式暂存相关文件
- 按需实现功能
- 配置化敏感信息
- 统一工具执行
- 报告真实结果
- 明确安全边界
- 保护用户修改

## 参考文档

### V2 核心文档
- [入口](docs/V2/README.md)
- [架构](docs/V2/architecture/overview.md)
- [接口](docs/V2/architecture/interfaces.md)
- [决策](docs/V2/architecture/decisions.md)
- [V0.1 计划](docs/V2/phases/v0.1/README.md)

### 设计细节
- [Agent 运行时](docs/V2/design/agent-runtime.md)
- [工作空间](docs/V2/design/workspace.md)
- [持久化](docs/V2/design/persistence.md)
- [安全](docs/V2/design/security.md)

### 完整路线
- [路线图](docs/V2/ROADMAP.md)
- [简化说明](docs/V2/SIMPLIFICATION.md)
