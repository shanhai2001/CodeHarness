# V0.3 - Skill / MCP / Hook 扩展

## 目标

在 V0.2 基础上增加可扩展性：
- **Skill** - 可重用的任务模板
- **MCP**（Model Context Protocol）- 外部上下文和工具
- **Hook** - 生命周期拦截和增强

## 核心功能

### 1. Skill 系统
**目标**：支持可重用的任务定义

**Skill 定义**（YAML 格式）：
```yaml
name: code-review
description: Review code changes for bugs and style
version: 1.0

inputs:
  - name: files
    type: list[string]
    required: true

instructions: |
  Review the following files for:
  1. Potential bugs
  2. Code style issues
  3. Security concerns
  
  Files: {{files}}

tools:
  - read_file
  - grep
  - ask_user

examples:
  - input: {files: ["src/main.py"]}
    expected: "Detailed review report"
```

**使用方式**：
```bash
# 注册 skill
codeharness skill add ./skills/code-review.yaml

# 使用 skill
codeharness run --skill code-review --input '{"files": ["src/main.py"]}'
```

**Skill 存储**：
- 位置：`~/.codeharness/skills/` 或项目 `.codeharness/skills/`
- 格式：YAML 文件
- 验证：Schema 校验

### 2. MCP 客户端
**目标**：集成外部上下文和工具提供者

**支持的 MCP 传输**：
- stdio（进程通信）
- HTTP/SSE（远程服务）

**MCP 能力**：
- **Resources** - 外部上下文（如 Jira issue、文档）
- **Tools** - 外部工具（如数据库查询）
- **Prompts** - 外部提示词模板

**配置示例**：
```yaml
mcp:
  enabled: false  # 默认关闭
  servers:
    - name: github
      command: npx
      args: ["-y", "@modelcontextprotocol/server-github"]
      env:
        GITHUB_TOKEN: ${GITHUB_TOKEN}
      trust: false  # 需要用户审批
    
    - name: docs-server
      type: http
      url: https://docs.example.com/mcp
      trust: false
```

**安全约束**：
- MCP 服务默认不信任
- 工具调用需要用户审批（除非明确信任）
- Resources 标记为 `untrusted`
- 限制输出大小和超时

### 3. Hook 系统
**目标**：在关键点拦截和增强行为

**Hook 类型**：

| Hook | 时机 | 用途 |
|------|------|------|
| `before_model_call` | 调用模型前 | 修改上下文、注入额外指令 |
| `after_model_response` | 模型响应后 | 过滤、转换、记录 |
| `before_tool_call` | 工具执行前 | 验证、修改参数、拒绝 |
| `after_tool_call` | 工具执行后 | 记录、转换结果 |
| `on_run_start` | 运行开始 | 初始化、通知 |
| `on_run_end` | 运行结束 | 清理、统计、通知 |

**Hook 实现**（Python）：
```python
# hooks/notify_slack.py
from codeharness.hooks import Hook, HookResult

class SlackNotifyHook(Hook):
    def on_run_end(self, event: RunEndEvent) -> HookResult:
        # 发送通知到 Slack
        send_slack_message(
            channel="#dev",
            text=f"任务 {event.run_id} 完成"
        )
        return HookResult(action="continue")
```

**配置**：
```yaml
hooks:
  enabled: true
  hooks:
    - name: slack-notify
      type: python
      module: hooks.notify_slack
      class: SlackNotifyHook
      events: [on_run_end]
      enabled: true
```

**安全约束**：
- Hook 是可信代码（用户编写或明确安装）
- 不能修改核心安全策略
- 超时会被强制终止
- 异常不会导致运行失败（记录警告）

## 数据模型

### skills 表
```sql
CREATE TABLE skills (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    version TEXT NOT NULL,
    definition TEXT NOT NULL,  -- YAML
    installed_at TEXT NOT NULL
);
```

### mcp_servers 表
```sql
CREATE TABLE mcp_servers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    config TEXT NOT NULL,  -- JSON
    trusted BOOLEAN NOT NULL DEFAULT 0,
    enabled BOOLEAN NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
```

## 接口扩展

### SkillRegistry
```python
class SkillRegistry:
    def register(self, skill_def: SkillDefinition) -> None:
        """注册 skill"""
        ...
    
    def get(self, name: str) -> Skill:
        """获取 skill"""
        ...
    
    async def execute(
        self,
        skill_name: str,
        inputs: dict
    ) -> SkillResult:
        """执行 skill"""
        ...
```

### McpClient
```python
class McpClient:
    async def list_resources(self) -> list[Resource]:
        """列出可用资源"""
        ...
    
    async def read_resource(self, uri: str) -> str:
        """读取资源内容"""
        ...
    
    async def list_tools(self) -> list[ToolDefinition]:
        """列出可用工具"""
        ...
    
    async def call_tool(
        self,
        name: str,
        arguments: dict
    ) -> ToolResult:
        """调用工具"""
        ...
```

### HookManager
```python
class HookManager:
    def register(self, hook: Hook) -> None:
        """注册 hook"""
        ...
    
    async def trigger(
        self,
        event_type: str,
        event: HookEvent
    ) -> list[HookResult]:
        """触发 hook"""
        ...
```

## 实施计划（11 个工作包）

| ID | 任务 | 前置 | 交付 |
|---|---|---|---|
| P3-01 | 基线验证 | V0.2 | 确认 V0.2 完成 |
| P3-02 | Skill Schema | P3-01 | YAML schema、验证 |
| P3-03 | Skill Registry | P3-02 | 注册、发现、存储 |
| P3-04 | Skill 执行 | P3-03 | 模板渲染、参数绑定、执行 |
| P3-05 | MCP PoC | P3-01 | 验证 MCP SDK、stdio/HTTP |
| P3-06 | MCP 客户端 | P3-05 | Resources、Tools 集成 |
| P3-07 | MCP 安全 | P3-06 | 信任机制、审批、限制 |
| P3-08 | Hook 框架 | P3-01 | HookManager、事件触发 |
| P3-09 | 内置 Hook | P3-08 | 审计、统计、通知 |
| P3-10 | CLI 集成 | P3-04, P3-07, P3-09 | skill/mcp/hook 命令 |
| P3-11 | 系统验证 | P3-10 | 完整测试和验收 |

**总计：约 6-8 周**

## 验收标准

### 必须通过
- [ ] 能注册和执行自定义 Skill
- [ ] MCP stdio 服务正常工作
- [ ] MCP HTTP 服务正常工作
- [ ] 不信任的 MCP 工具需要审批
- [ ] Hook 能正确触发和执行
- [ ] Hook 超时不影响主流程
- [ ] MCP 资源标记为 untrusted

### 功能测试
- [ ] Skill 参数验证
- [ ] Skill 模板渲染
- [ ] MCP 资源读取
- [ ] MCP 工具调用
- [ ] Hook 修改工具参数
- [ ] Hook 记录审计日志

## 配置示例

```yaml
# 完整配置示例
skills:
  paths:
    - ~/.codeharness/skills
    - .codeharness/skills

mcp:
  enabled: false
  timeout: 30
  max_output_size: 1048576  # 1MB
  servers:
    - name: github
      command: npx
      args: ["-y", "@modelcontextprotocol/server-github"]
      env:
        GITHUB_TOKEN: ${GITHUB_TOKEN}
      trust: false

hooks:
  enabled: true
  timeout: 10
  hooks:
    - name: audit-logger
      type: builtin
      class: AuditLoggerHook
      events: [before_tool_call, after_tool_call]
```

## 技术风险

| 风险 | 影响 | 缓解 |
|------|------|------|
| MCP SDK 不稳定 | 高 | PoC 验证，锁定版本 |
| MCP 服务超时 | 中 | 设置超时，降级处理 |
| Hook 影响性能 | 中 | 异步执行，限制超时 |
| Skill 格式复杂 | 低 | 提供示例和文档 |

## 未来演进

V0.3 之后可以考虑：
- Skill 市场（共享和发现）
- MCP 服务发现
- Hook 的优先级和依赖
- 更多内置 Hook（Git、Slack、Jira 等）
