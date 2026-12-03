# CodeHarness 快速开始

CodeHarness 是一个本地优先的 AI 编程助手，支持文件读写、搜索、Git 操作和受控命令执行。V0.1 通过命令行与 OpenAI 兼容的模型交互，无需 Docker、数据库服务或 Node.js。

## 系统要求

- **Python**: 3.10 或更高版本
- **平台**: 当前在 macOS 验证；其他平台的递归搜索、写入操作和 Git 功能可能不可用或受限
- **模型**: OpenAI 兼容 API（需要自行配置端点和凭据）

## 安装

### 从源码安装

```bash
# 克隆仓库（替换为实际仓库 URL）
git clone "your-repository-url"
cd codeharness

# 安装项目（推荐使用 uv 或 pip）
pip install -e .

# 验证安装
codeharness --help
```

安装后可以通过以下两种方式运行：
- 已安装命令：`codeharness`
- Python 模块：`python -m codeharness.interaction.cli`

## 配置

### 必需配置

CodeHarness 需要明确配置模型端点、标识、能力和凭据，**不提供默认模型或 API key**。

### 环境变量配置（推荐）

通过环境变量配置模型和凭据。先替换占位符为实际值，再执行命令：

```bash
# 模型端点和标识（必需，先替换引号内的占位符为实际值）
export CODEHARNESS_MODEL_BASE_URL="your-actual-base-url"
export CODEHARNESS_MODEL_ID="your-actual-model-id"

# 模型上下文和输出限制（必需，替换为实际数字）
export CODEHARNESS_MODEL_CONTEXT_WINDOW=actual-window-size
export CODEHARNESS_MODEL_MAX_OUTPUT_TOKENS=actual-output-limit

# 模型能力声明（必需）
export CODEHARNESS_MODEL_SUPPORTS_TOOLS=true
export CODEHARNESS_MODEL_SUPPORTS_STREAMING=true
```

**API 凭据**（选择以下一种方式）：

方式 1 - zsh 交互式输入（不留 shell 历史）：
```zsh
read -s "CODEHARNESS_MODEL_API_KEY?Enter API Key: "
export CODEHARNESS_MODEL_API_KEY
```

方式 2 - bash 交互式输入：
```bash
read -s -p "Enter API Key: " CODEHARNESS_MODEL_API_KEY
export CODEHARNESS_MODEL_API_KEY
```

方式 3 - 从密钥管理器预先设置的环境变量引用：
```bash
export CODEHARNESS_MODEL_API_KEY_ENV="YOUR_EXISTING_KEY_VAR"
```

**重要提示**：
- API key 只能通过环境变量提供，不能写入配置文件
- 模型能力（`supports_tools`、`supports_streaming`）不能自动推测，必须显式声明
- 上下文窗口和输出 token 限制必须匹配实际模型能力

### 全局配置文件（可选）

在 `~/.codeharness/config.yaml` 创建全局配置（可选）：

```yaml
schema_version: 1

model:
  provider: openai-compatible
  base_url: ${CODEHARNESS_MODEL_BASE_URL}
  model_id: ${CODEHARNESS_MODEL_ID}
  api_key_env: CODEHARNESS_MODEL_API_KEY
  # 以下值必须根据实际模型能力填写
  context_window: <actual-context-window>
  max_output_tokens: <actual-max-output>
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

**配置说明**：
- `${CODEHARNESS_MODEL_BASE_URL}` 和 `${CODEHARNESS_MODEL_ID}` 是环境变量插值，仅支持这两个字段
- `base_url` 只能是 HTTP/HTTPS，不能包含用户名、密码、查询参数或片段
- `api_key_env` 指定包含 API key 的环境变量名称
- `context_window` 和 `max_output_tokens` 必须根据实际模型能力填写
- 配置文件不能包含明文密钥

### 权限模式

CodeHarness 支持三种权限模式，默认为最安全的 `read-only`：

| 模式 | 允许操作 | 限制 |
|------|---------|------|
| `read-only` | 读取文件、列表、搜索、只读 Git | 禁止写文件、禁止 Shell 命令 |
| `workspace-write` | 上述操作 + 受控文件写入和编辑 | 禁止宿主 Shell、越界写入 |
| `trusted` | 上述操作 + 明确授权的宿主 Shell | **非沙箱**，需显式启用 |

通过环境变量修改权限模式：

```bash
# 允许写入工作区文件
export CODEHARNESS_PERMISSION_MODE="workspace-write"

# 启用宿主 Shell（需要 trusted 模式，非沙箱）
export CODEHARNESS_PERMISSION_MODE="trusted"
export CODEHARNESS_ALLOW_UNSANDBOXED_SHELL=true
```

**安全提示**：
- `trusted` 模式下的 Shell 命令不运行在沙箱中，可访问宿主系统资源
- 默认会请求审批，但这**不是安全隔离**
- 进程超时或取消可能无法清理脱离进程组的子进程
- 状态未知的操作不会自动重试

### 数据目录

CodeHarness 将数据存储在用户私有目录：

- **默认位置**: `~/.codeharness/`
- **自定义位置**: `export CODEHARNESS_HOME="/path/to/data"`

数据目录包含：
- `business.sqlite` - 业务数据库（会话、运行、工具记录）
- `checkpoint.sqlite` - 执行检查点（用于恢复）
- `config.yaml` - 全局配置（可选）
- `audit.jsonl` - 工具审计日志
- `execution.lock` - 进程锁

**目录必须满足**：
- 仅当前用户可访问（权限 `0700`）
- 由当前用户拥有
- 不是符号链接

## 使用方式

### 交互模式（默认）

在当前目录启动交互式会话：

```bash
codeharness
```

或指定工作目录：

```bash
codeharness --cwd /path/to/project
```

**交互命令**：
- 输入消息与 AI 对话
- `Ctrl+D` - 正常退出（退出码 0）
- `Ctrl+C` - 取消当前操作（退出码 130）

等待用户回答时：
- 单选题：输入选项编号
- 多选题：输入多个编号，逗号分隔
- 文本问答：直接输入文本
- `Ctrl+D` 或 `Ctrl+C` - 保留等待状态，显示运行 ID（退出码 3 或 130）

### 非交互模式

执行单次任务：

```bash
# 执行命令并显示友好输出
codeharness run "分析 src/ 目录结构"

# JSONL 格式输出（适合脚本处理）
codeharness run "检查代码风格问题" --json
```

### 恢复等待的运行

运行遇到需要用户回答的问题时会返回运行 ID，使用 `resume` 继续：

```bash
# 恢复并回答问题（替换 your-run-id 为实际运行 ID）
codeharness resume "your-run-id"
```

系统会显示等待的问题和选项，输入答案后继续执行。

### 列出会话

查看当前工作区的活动会话：

```bash
codeharness sessions

# 指定工作目录
codeharness sessions --cwd /path/to/project
```

### 退出码

CLI 返回明确的退出码用于脚本集成：

| 退出码 | 含义 |
|--------|------|
| 0 | 运行成功完成 |
| 1 | 运行失败或配置错误 |
| 2 | 参数错误 |
| 3 | 等待用户输入（可用 resume 继续） |
| 130 | 用户取消（Ctrl+C） |

## 配置示例

```bash
# 示例：允许文件写入权限
export CODEHARNESS_PERMISSION_MODE="workspace-write"

# 示例：通过已有环境变量引用凭据
export CODEHARNESS_MODEL_API_KEY_ENV="YOUR_EXISTING_KEY_VAR"
```

## 功能与限制

### 当前支持

- ✅ 文件读取、列表、glob、grep
- ✅ 文件写入（需要 `workspace-write` 权限）
- ✅ 精确字符串编辑（唯一匹配、预期版本校验）
- ✅ 只读 Git diff
- ✅ 受控 Shell 命令（需要 `trusted` 权限和明确授权）
- ✅ 多轮对话与上下文保持
- ✅ 跨进程检查点恢复
- ✅ 工具执行审计
- ✅ 已知凭据自动脱敏

### 已知限制

#### 平台支持
- **macOS**: 当前实现和测试平台（ARM64）
- **其他平台**: 递归搜索、嵌套文件写入操作和 Git 功能可能不可用或受限

#### 文件操作
- 文件编辑要求**唯一精确匹配**，不支持模糊匹配或正则表达式
- 写入时需要提供预期文件哈希，冲突时拒绝操作
- **写入限制（ADR-027）**：最终身份校验与 rename 之间存在外部写入竞争窗口，不能视为跨进程原子比较并交换；并发目录移动无法提供一致快照
- macOS 文件替换使用同卷私有临时目录；不同卷、不支持的元数据或平台明确拒绝
- 不支持符号链接目标写入

#### Shell 执行
- **不是沙箱**：`trusted` 模式下的命令运行在宿主系统，可访问所有资源
- 审批机制不能防止恶意代码执行
- 超时或取消可能无法清理所有子进程
- 状态未知的操作会标记为 `UNKNOWN`，需要人工核对

#### 恢复与重试
- 工具结果状态为 `RUNNING` 或 `UNKNOWN` 时会阻止同一工作区的新运行
- 状态未知的外部操作（如部分完成的 Shell 命令）**不会自动重试**
- **必须由可信人员人工核对**工作区状态（文件变更、进程残留等）后才能继续
- 当前版本无产品化对账入口，需要可信人员访问数据库和工作区

#### 凭据识别
- 只能脱敏已知凭据（配置中声明的 API key）
- **无法自动识别未知凭据**（如工具输出中的密钥、token）
- 审计日志和事件可能包含未识别的敏感信息

#### Git 操作
- 只读操作在临时副本上执行，不保证文件系统一致快照
- 不支持外部 diff 工具、文本转换器或自定义钩子
- 拒绝包含外部配置、共享对象库或不支持仓库格式的项目
- 文件系统阻塞时无法中断或超时

#### 并发与争用
- SQLite 单写者模型，高并发场景可能遇到锁竞争
- 同一工作区的会话数量有上限（防止资源耗尽）
- 进程崩溃后，租约过期前其他进程无法接管未完成的运行

#### 模型支持
- 仅支持 OpenAI 兼容协议
- 不支持其他原生协议（如 Anthropic Claude API）
- 模型能力必须显式配置，不会自动探测

#### 长期记忆
- V0.1 不包含长期记忆功能
- 只有会话内的短期上下文（通过 LangGraph State）
- 跨会话记忆计划在 V0.2 通过 Mem0 OSS 实现

## 故障排查

### 配置错误

**错误**: `配置错误：configure model URL, ID, context/output limits, capabilities and credential`

**原因**: 模型配置不完整或凭据缺失

**解决**:
1. 确认已设置所有必需的环境变量
2. 检查 API key 是否正确设置
3. 验证 `supports_tools` 和 `supports_streaming` 均为 `true`

### 数据目录权限错误

**错误**: `配置错误：data directory must be private and owned by the user`

**原因**: `~/.codeharness/` 目录权限不正确

**要求**: 目录权限必须为 `700`（仅用户可访问），且由当前用户拥有

**解决**:
```bash
# 检查目录权限和所有者
ls -ld ~/.codeharness

# 如果目录不存在，创建时设置正确权限
mkdir -m 700 ~/.codeharness

# 创建配置文件时，确认文件不存在后使用 umask 保护（不覆盖已有文件）
# 注意：手动编辑或使用不会覆盖的编辑器创建配置
```

### 工具状态未知

**警告**: `警告：存在未知副作用，请人工核对`

**原因**: 进程崩溃或超时导致工具执行状态不确定

**解决**:
1. 人工检查工作区状态（文件变更、进程残留等）
2. 当前版本无产品化解除方式，需继续暂停操作
3. 状态未知时不得继续新的运行

### 恢复阻塞

**错误**: 新运行被拒绝，提示存在未知工具记录

**原因**: 同一工作区有 `UNKNOWN` 状态的工具记录

**解决**:
1. **必须暂停操作**，不要继续尝试新运行
2. 检查 `~/.codeharness/audit.jsonl` 确认问题工具
3. **当前版本无产品化解除方式**，需要可信人员直接访问数据库和工作区排查实际状态（文件变更、进程残留、外部副作用）
4. 人工核对后仍需继续暂停，禁止直接修改数据库或清理数据以绕过安全检查

### 模型连接失败

**症状**: 模型请求超时或认证失败

**排查**:
1. 验证 `CODEHARNESS_MODEL_BASE_URL` 可访问
2. 检查 API key 有效性
3. 确认模型 ID 存在且可用
4. 查看网络连接和代理设置

## 安全建议

1. **环境变量管理**: 使用密钥管理工具预先设置环境变量，不要将 API key 提交到版本控制或写入 shell 历史
2. **权限模式**: 除非必要，保持 `read-only` 模式
3. **宿主命令**: 仅在完全信任的项目中启用 `allow_unsandboxed_shell`
4. **审计日志**: 定期检查 `~/.codeharness/audit.jsonl` 了解工具执行历史
5. **数据隔离**: 不同项目使用不同的会话，避免上下文泄漏
6. **敏感项目**: 注意 AI 模型可能将数据用于训练（取决于提供商政策）

## 下一步

- 阅读 [客户端与 API](design/clients.md) 了解 CLI 详细协议
- 查看 [安全设计](design/security.md) 了解权限边界
- 查看 [配置与错误](design/config_and_errors.md) 了解配置层级
- 参考 [开发约束](../AGENTS.md) 了解项目规范
- 计划功能请参考 [实施路线](roadmap/phase1.md)

## 获取帮助

```bash
# 查看命令帮助
codeharness --help
codeharness run --help
codeharness resume --help
codeharness sessions --help
```

**重要提示**: V0.1 是本地 CLI 实现，不包括 Web UI、API 服务器或长期记忆。这些功能计划在后续版本中提供。
