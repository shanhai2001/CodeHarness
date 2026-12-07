# CodeHarness Skills 功能设计

## 1. 设计目标

Skills 是 CodeHarness Agent Runtime 的可复用能力扩展机制。用户通过接入本地 Skill 目录，为 Agent 提供特定任务的执行流程、领域知识、参考资料及辅助脚本。

本模块遵循 Agent Skills 开放规范，复用现有 Agent Loop、Context Builder、工具系统、权限系统和会话状态，不引入额外服务或专用数据库。

### 1.1 功能范围

| 功能 | 说明 |
| --- | --- |
| 本地 Skills 发现 | 自动扫描用户全局目录和当前工作空间目录 |
| 本地接入 | 支持从本地目录导入或直接放置标准 Skill 目录 |
| 手动调用 | 在聊天输入框输入 `/`，选择 Skill 或输入 `/skill-name` |
| 自动调用 | 当前模型根据 Skill 描述自行决定是否加载 |
| 渐进式加载 | 元数据、完整指令、附属资源分层加载 |
| Skills 管理 | 列表、搜索、详情、启用/禁用、调用策略、刷新、移除已导入的 Skill |
| 上下文管理 | 对当前任务已激活的 Skill 去重，并处理上下文压缩后的恢复 |

### 1.2 不在本期范围内的功能

- GitHub、远程仓库、URL 安装以及在线 Skills 市场。
- ZIP 安装、在线更新、版本管理系统。
- 内置 `skill-creator`、`skill-installer` 或其他预装 Skill。
- 图形化 Skill 创建、编辑、工作流编排。
- Skill 专用监控、指标统计及 Langfuse 接入。
- 独立 Skill Router、Embedding 检索、向量数据库、独立 Skill Runtime。

## 2. Skills 的定位

| 模块 | 职责 | 示例 |
| --- | --- | --- |
| Tools | 提供原子操作能力 | 读取文件、执行命令 |
| MCP | 接入外部工具和资源 | 数据库、外部服务 |
| Skills | 指导 Agent 如何完成某类任务 | 代码审查、系统化调试 |
| Memory | 保存历史经验和用户信息 | 历史决策、用户偏好 |
| AGENTS.md | 定义项目长期约束 | 编码规范、项目约定 |
| SubAgent | 委派独立任务 | 独立执行代码分析 |

Skill 不是独立 Agent，也不是新的工具执行引擎。它主要提供任务相关的指令，由现有 Agent Runtime 使用已有工具完成操作。

## 3. Skill 文件规范

采用 [Agent Skills 开放规范](https://agentskills.io/specification)，不定义新的 Skill 文件格式。

### 3.1 目录结构

```text
code-review/
├── SKILL.md              # 必需：元数据和核心指令
├── references/           # 可选：参考资料
│   └── security.md
├── scripts/              # 可选：辅助脚本
│   └── check.py
└── assets/               # 可选：模板及其他资源
    └── report-template.md
```

一个 Skill 对应一个目录，目录内必须存在 `SKILL.md`。允许其他资源目录，资源不在发现阶段读取或执行。

### 3.2 SKILL.md 示例

```markdown
---
name: code-review
description: 审查代码变更，发现潜在 Bug、安全漏洞和性能问题。适用于代码审查及提交前检查。
license: MIT
metadata:
  author: example
  version: "1.0.0"
---

# Code Review

## 执行步骤

1. 使用 git diff 获取代码变更。
2. 分析修改涉及的模块。
3. 检查正确性、安全性和性能问题。
4. 按严重程度输出审查结果。

## 参考资料

涉及安全审查时，读取 references/security.md。
需要报告模板时，读取 assets/report-template.md。
```

### 3.3 元数据

| 字段 | 必需 | 处理方式 |
| --- | --- | --- |
| `name` | 是 | 1–64 字符，小写字母、数字和连字符；不能以连字符开头或结尾，不能包含连续连字符，必须匹配目录名 |
| `description` | 是 | 非空，最多 1024 字符，用于模型选择及 UI 展示 |
| `license` | 否 | 原样保留并展示 |
| `compatibility` | 否 | 原样保留并展示，不自动安装依赖 |
| `metadata` | 否 | 可选字符串键值映射，如作者、版本 |
| `allowed-tools` | 否 | 实验性字段，保留但本期不赋予任何额外权限 |

额外字段原样保留，不要求第三方 Skill 修改其文件。对于已识别且可能限制自动调用的扩展字段（如 `disable-model-invocation: true`），采取保守策略：仅允许手动调用。其他 Agent 专属运行机制不保证兼容，详情页可提示未支持的字段。

解析失败的 Skill 不进入可调用列表，管理页显示具体校验错误；单个文件损坏不影响其他 Skills。

## 4. 本地存储与发现

### 4.1 作用域与目录

| 作用域 | 主目录 | 说明 |
| --- | --- | --- |
| 全局 | `~/.codeharness/skills/` | 当前服务用户的所有工作空间可用 |
| 项目 | `<workspace>/.agents/skills/` | 仅当前工作空间可用，便于跨 Agent 共享 |

兼容读取的目录按作用域内优先级从高到低排列：

```text
全局：
~/.codeharness/skills/
~/.agents/skills/
~/.claude/skills/

项目：
<workspace>/.agents/skills/
<workspace>/.codeharness/skills/
<workspace>/.claude/skills/
<workspace>/.opencode/skills/
```

主目录为 CodeHarness 的本地导入目标。兼容目录仅用于发现与读取，不由管理 API 修改或删除。第一版扫描每个根目录的直接子目录，不递归扫描整个工作空间，也不向上搜索父级项目目录。

全局路径以运行后端进程的用户目录为准，不等同于浏览器所在设备的用户目录。多用户部署时须使用现有用户隔离机制；若现有系统为单用户本地部署，则复用该模式。

### 4.2 发现与冲突处理

1. 枚举配置目录下的直接子目录，查找 `SKILL.md`。
2. 校验真实路径、文件大小和 YAML Frontmatter，仅提取元数据。
3. 使用作用域、来源目录和工作空间标识生成稳定的内部 Skill ID。
4. 按项目级优先于全局级、同作用域按上文目录顺序的规则处理同名 Skill。
5. 保留所有发现记录供管理页展示，标记有效项、被覆盖项、禁用项及无效项。
6. 生成当前工作空间可供 Agent 使用的 Skill 列表。

优先级先解析，再校验信任和调用策略。若高优先级 Skill 被禁用、未获信任或解析失败，不静默调用同名的低优先级 Skill。若无法从损坏的元数据取得名称，按合法目录名识别冲突。

同名 Skill 的内部 ID 不同，手动和自动调用均只允许加载当前有效的 Skill。前端展示被覆盖原因，避免同一个 `/skill-name` 指向多个目录。

### 4.3 刷新策略

- 服务启动：扫描全局 Skills。
- 打开工作空间：扫描当前工作空间 Skills。
- 新任务开始：按目录及 `SKILL.md` 修改时间检查缓存，必要时刷新。
- 导入、移除或用户点击刷新：主动刷新对应作用域。

第一版使用内存 Registry 和文件修改时间，不引入文件监听服务。修改时间仅用于缓存失效判断，不能作为安全信任凭据。

## 5. 本地接入与管理

### 5.1 接入方式

支持两种方式，不提供在线安装：

**方式一：直接放置目录。** 用户将完整 Skill 目录复制到主目录或兼容目录，点击刷新即可发现。例如：

```bash
mkdir -p ~/.codeharness/skills
cp -R /path/to/code-review ~/.codeharness/skills/
```

**方式二：前端选择本地目录导入。** 复用现有工作空间目录选择能力，选择单个 Skill 目录，或包含多个 Skill 的父目录。后端扫描并预览，用户勾选要导入的 Skill，选择全局或当前项目作用域，确认后复制到主目录。

对于普通 Web 浏览器，目录选择应基于现有后端文件浏览接口或本地目录选择能力；不能假定浏览器可以取得客户端真实绝对路径。本期不新增文件上传协议。若前后端不在同一台机器，用户应先把 Skill 文件放到后端可访问的目录，再进行导入。

### 5.2 导入流程

```mermaid
flowchart TD
    A[选择本地目录] --> B[扫描候选 Skills]
    B --> C[解析元数据并校验文件]
    C --> D[展示名称、描述、来源与冲突]
    D --> E[选择 Skill 和安装作用域]
    E --> F[用户确认]
    F --> G[复制到临时目录并复验]
    G --> H[原子移动至目标目录]
    H --> I[刷新 Registry]
```

导入时不执行脚本、不安装依赖。若目标目录已存在，返回冲突，默认不覆盖；用户可以取消或明确确认替换 CodeHarness 管理的目录。替换时保留原目录直至新目录校验成功；失败时恢复原目录。批量导入逐个返回结果，不要求整批事务。

对于已经位于扫描目录的 Skill，直接发现即可，无须复制一份。

### 5.3 调用策略

| 策略 | 自动调用 | 手动调用 |
| --- | --- | --- |
| 自动调用（默认，已信任时） | 是 | 是 |
| 仅手动调用 | 否 | 是 |
| 禁用 | 否 | 否 |

未经信任的 Skill 不提供给模型，也不能直接手动加载。用户确认后才可使用。Skill 文件声明、工作空间信任和用户配置以最严格限制为准。

## 6. 渐进式加载

### 6.1 三个加载层次

| 层次 | 加载内容 | 时机 |
| --- | --- | --- |
| Level 1 | `name`、`description` | 构建模型上下文时，提供自动调用候选 |
| Level 2 | 完整 `SKILL.md` 正文与资源根路径 | 手动选择或模型调用加载工具时 |
| Level 3 | `references/`、`scripts/`、`assets/` 等 | 模型实际需要时，通过现有工具读取或执行 |

不在会话启动时将所有 Skill 正文注入上下文，不在自动发现时读取所有参考资料。

### 6.2 Skill 加载工具

在现有工具系统中注册一个内部工具：

```python
load_skill(name: str)
```

工具说明：当任务与某个可用 Skill 描述匹配时，调用该工具加载完整指令。`name` 必须来自当前有效且允许自动调用的 Skill 列表。

示例调用：

```json
{
  "name": "load_skill",
  "arguments": {"name": "code-review"}
}
```

示例返回（结构示意）：

```json
{
  "skill_name": "code-review",
  "base_directory": "/home/user/.codeharness/skills/code-review",
  "content": "# Code Review\n\n## 执行步骤\n...",
  "resources": ["references/security.md", "scripts/check.py"]
}
```

`resources` 为可选、有限长度的相对路径清单，不包含资源正文。工具需通过当前任务的 workspace 和用户上下文解析名称，不接受模型传入任意文件路径。

手动调用与自动调用复用同一个 Loader 服务；手动调用不需要让模型再调用一次 `load_skill`。

### 6.3 资源访问与脚本执行

- 通过现有文件读取工具按需读取参考资料和模板。
- 通过现有 Shell Tool 执行必要的脚本，继续使用原有沙箱和审批机制。
- 若现有文件工具只允许读取工作空间内文件，则为已授权 Skill 根目录增加精确的只读资源授权，或复用等价的受控读取能力，不扩大到整个用户目录。
- 加载 Skill 不等于授权执行脚本，也不自动授予写入或网络权限。

## 7. Skill 调用机制

### 7.1 自动调用

Context Builder 提供当前有效、允许自动调用的 Skills 元数据，并按需注册 `load_skill` 工具。候选列表只在一个固定位置注入（建议置于工具描述或独立上下文块，二选一），避免重复消耗 Token。

```mermaid
flowchart TD
    A[用户发送任务] --> B[Context Builder 提供 Skill 元数据]
    B --> C[当前 LLM 判断是否需要 Skill]
    C -->|需要| D[调用 load_skill]
    D --> E[校验权限并加载完整指令]
    E --> F[继续 Agent Loop]
    C -->|不需要| F
```

直接使用当前执行任务的模型进行语义判断，不引入独立分类模型或向量检索。没有可自动调用的 Skill 时，不必暴露 `load_skill` 工具。

### 7.2 手动调用：使用 `/`

在聊天输入框输入 `/`，展示斜杠命令菜单。Skills 作为其中的一个分组，支持按名称、描述搜索。

```text
/                         打开命令菜单
/code                     筛选匹配的 Skill
/code-review 检查当前分支的代码变更
```

用户可以通过鼠标或键盘（↑、↓、Enter、Esc）完成选择。选中后显示可移除的 Skill 标签，用户继续输入任务内容。支持同一次请求选择多个 Skill。

```text
[ code-review × ] [ systematic-debugging × ]
检查并修复当前分支的并发问题
```

如果现有前端已支持斜杠系统命令，则合并到同一个菜单，不建立第二套命令入口。系统命令优先；同名 Skill 可通过 `/skill <name>` 显式选择，菜单同时显示冲突提示。

仅在输入框开头或明确启动命令选择的输入位置识别 `/`。普通文本中的路径（如 `/usr/bin/python`）、URL、代码片段不应被全局替换。前端提交时使用结构化 Skill ID，不依赖模型从文本推断用户选择；CLI 若有需要，可在其命令层解析前导斜杠语法并转换为同一结构。

### 7.3 手动调用流程

```mermaid
flowchart TD
    A[输入斜杠并选择 Skill] --> B[发送消息与 skill_ids]
    B --> C[校验工作空间、有效性和调用策略]
    C -->|成功| D[加载 SKILL.md 并激活]
    C -->|失败| E[返回明确错误，不静默执行]
    D --> F[构建上下文]
    F --> G[执行 Agent Loop]
```

用户手动选择后，Runtime 在首次模型调用前加载完整指令。用户选择的 Skill 仍必须通过权限和信任校验。多个 Skill 按用户选择顺序加载；如指令冲突，以系统和项目约束、明确的用户任务为准，必要时请用户选择，不允许 Skill 覆盖更高层权限约束。

## 8. 上下文与会话生命周期

### 8.1 上下文集成

逻辑构成如下（不代表固定的模型消息角色或物理排列顺序）：

```text
Agent Context
├── System Instructions
├── Project Instructions (AGENTS.md)
├── Memory Context
├── Available Skills       # 自动调用候选元数据
├── Activated Skills       # 当前任务已加载的 Skill 指令
├── Conversation History
└── User Message
```

自动加载的正文初始由工具结果提供，手动加载的正文由 Runtime 在首次请求前提供。两者统一记录到当前任务状态。Context Builder 必须避免将仍存在于历史工具结果中的正文再次注入。

第三方 Skill 正文是受信任范围内的任务指导，不具有高于系统指令、安全规则或用户授权的权限；不应无条件将第三方正文提升为系统级指令。

### 8.2 激活状态

建议复用现有任务/会话状态，记录以下信息：

```python
@dataclass
class ActivatedSkill:
    skill_id: str
    name: str
    content_hash: str
    content_snapshot: str
    base_directory: str
    invocation: Literal["manual", "auto"]
```

同一任务内同一 Skill 去重。模型再次调用已加载 Skill 时，若正文仍在上下文中，仅返回已激活状态；若已丢失，则由 Context Builder 恢复正文一次。

### 8.3 上下文压缩与文件变更

| 场景 | 处理方式 |
| --- | --- |
| Agent Loop 多次模型调用 | 保留当前任务已激活的 Skill，避免重复注入 |
| 同一任务暂停、审批或恢复 | 复用现有任务状态，继续保留已激活 Skill |
| 上下文压缩 | 保护有效 Skill 正文，或压缩后按快照恢复 |
| 当前任务结束 | 清理任务级激活状态；不强制继承到下一任务 |
| 下一轮继续旧任务 | 若现有 Runtime 支持任务续接则复用；否则重新按描述加载或由用户手动选择 |
| 文件发生变化 | 当前任务继续使用已加载的正文快照；新任务加载新版本 |
| Skill 被禁用、撤销信任或移除 | 在后续模型调用/工具执行边界重新校验，移除激活状态；已产生的外部操作不可撤回 |

脚本及资源是按需访问的本地文件，并非完整快照。受信任的外部 Skill 内容发生变更时，应重新确认信任后才允许后续资源访问，避免正文快照与被替换脚本之间产生安全问题。Skill 指令不自动写入长期 Memory。

第一版优先复用现有 Context Builder 的预算机制，限制元数据及正文大小；达到上下文上限时返回明确提示或拒绝额外加载，不静默截断已激活的核心指令。

## 9. 前端设计

### 9.1 设置入口与列表页

在现有设置一级菜单中增加 `Skills`，与模型供应商等功能并列。采用列表页 → 详情页的导航方式。

```text
设置 / Skills
┌─────────────────────────────────────────────────────────┐
│ Skills                         [刷新] [从本地导入]      │
│ 管理 Agent 可使用的本地 Skills                           │
│ [全部] [全局] [当前项目]                                │
│ [搜索名称或描述.................................]        │
│                                                         │
│ code-review                   全局    自动调用    >      │
│ 审查代码变更、检查漏洞及代码质量                          │
│                                                         │
│ systematic-debugging          项目    自动调用    >      │
│ 系统化定位程序异常                                      │
│                                                         │
│ git-release                   全局    仅手动      >      │
│ 发布相关流程                                            │
└─────────────────────────────────────────────────────────┘
```

以上为示例数据，不代表系统预装这些 Skills。

列表展示名称、描述、作用域、调用策略及有效状态。未信任、无效、被覆盖的 Skill 显示原因。未打开工作空间时仅展示全局 Skills。无 Skill 时提示主目录位置及本地导入入口。

### 9.2 详情页

展示以下信息：

- 名称、描述、作用域、来源路径、可选版本及许可证。
- 调用策略：自动调用、仅手动调用、禁用。
- 信任状态及校验错误、冲突提示（如有）。
- `SKILL.md` Markdown 只读预览，资源文件列表及文本预览。
- 已导入至 CodeHarness 管理目录的 Skill 提供移除入口；外部发现项只读，可禁用但不能从管理页删除原始目录。

不提供 Skill 编辑器、创建向导、远程更新按钮或监控页面。

### 9.3 本地导入页面

```text
选择本地目录 → 扫描候选 → 勾选 Skill → 选择作用域 → 确认导入
```

名称、描述和文件结构由系统自动解析。用户只需选择目录、候选 Skill 和作用域，不填写重复元数据。发现同名冲突或不安全文件时展示具体原因。

### 9.4 聊天页面

输入 `/` 时显示现有命令及 Skills 分组；禁用、未信任、无效或被覆盖的 Skill 不进入可选择列表。仅手动调用的 Skill 正常显示。

在现有聊天工具事件 UI 中可显示已加载的 Skill 名称，便于用户知道当前执行方式；不增加新的链路监控或指标采集功能。

## 10. 后端设计

### 10.1 模块划分

```mermaid
flowchart TD
    UI[Web / CLI] --> API[Skill API]
    API --> S[Skills Service]
    S --> R[Registry / Discovery]
    S --> P[Parser / Policy]
    S --> I[Local Importer]
    R --> FS[(Local Filesystem)]
    I --> FS
    Runtime[Agent Runtime] --> L[Skill Loader]
    L --> S
    Runtime --> C[Context Builder]
    L --> C
    Runtime --> T[Existing Tools / Permissions]
```

建议新增一个 Python 包，根据现有项目目录实际位置接入：

```text
skills/
├── __init__.py
├── models.py      # 数据结构
├── registry.py    # 发现、冲突解析、缓存和查询
├── parser.py      # SKILL.md 解析与格式校验
├── service.py     # 加载、调用策略及信任校验
└── importer.py    # 本地扫描、复制、替换与移除
```

不单独引入 Repository、Factory、Provider 等多层抽象。只有当模块实际增长后才拆分 Discovery、Loader 或 Policy 文件。

### 10.2 核心数据结构

```python
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

Scope = Literal["global", "project"]
InvocationPolicy = Literal["auto", "manual", "disabled"]


@dataclass(frozen=True)
class Skill:
    id: str
    name: str
    description: str
    directory: Path
    scope: Scope
    workspace_id: str | None
    source_root: Path
    policy: InvocationPolicy
    trusted: bool
    managed: bool
    effective: bool
    version: str | None = None
    error: str | None = None
```

上例为逻辑模型；解析失败项可使用单独的发现结果或错误记录，不强行构造合法 Skill。`managed` 表示有本地导入记录、由 CodeHarness 管理的目录，不等同于所有位于主目录的 Skill。`id` 使用稳定的作用域、工作空间及来源标识生成，不使用名称作为全局唯一键。

### 10.3 存储方案

| 数据 | 存储方式 |
| --- | --- |
| Skill 正文与附属资源 | 本地文件系统 |
| 名称、描述、可选版本 | SKILL.md Frontmatter |
| 用户调用策略与信任记录 | 现有配置存储 |
| 导入来源及管理归属 | 现有配置存储中的少量本地记录 |
| Skill Registry | 内存缓存 |
| 当前任务已激活的 Skills | 现有任务/会话状态 |

不新增专用数据库表。若现有配置存储不支持按 Skill ID 保存记录，则使用一个原子更新的本地配置文件作为最小补充，而不是引入新的数据库服务。

### 10.4 API 建议

沿用现有 API 路由、鉴权、错误模型和 workspace 标识；以下路径为建议，不要求重构现有接口。

| Method | API | 功能 |
| --- | --- | --- |
| GET | `/api/skills` | 列表、搜索、作用域筛选 |
| GET | `/api/skills/{id}` | 详情及正文预览 |
| POST | `/api/skills/discover` | 预扫描本地导入目录 |
| POST | `/api/skills/import` | 确认导入选中的本地 Skills |
| PATCH | `/api/skills/{id}` | 修改调用策略及经用户确认的信任状态 |
| DELETE | `/api/skills/{id}` | 移除 CodeHarness 管理的 Skill |
| POST | `/api/skills/refresh` | 刷新当前作用域 |
| GET | `/api/skills/{id}/files` | 资源文件列表 |
| GET | `/api/skills/{id}/file?path=...` | 读取指定文本资源 |

预扫描返回短期、绑定当前用户与工作空间的候选 ID，确认导入时重新验证源路径及文件内容，避免预览后文件被替换。复用现有文件浏览接口选择源目录，不新增任意路径读取接口。资源预览只接受 Skill 内部相对路径。

聊天请求新增可选字段 `skill_ids`：

```json
{
  "message": "检查当前分支的代码变更",
  "skill_ids": ["skill_example_id"]
}
```

原有聊天客户端不传该字段时，行为保持兼容。所有 ID 均须由后端按当前 workspace、用户、有效性、信任及调用策略重新校验。

## 11. 权限与安全

即使 Skill 来自本地，也可能包含不安全脚本、提示词或指向目录外的文件链接。

| 风险 | 约束 |
| --- | --- |
| 未经授权的目录读取 | 本地浏览及导入复用已有用户权限和文件系统授权 |
| 外部 Skill 隐式执行 | 首次使用需确认信任，未信任时不向模型提供正文 |
| 恶意脚本 | 导入及加载时不执行；运行时复用 Shell 权限、沙箱和审批 |
| 路径穿越及符号链接 | 校验规范化真实路径，拒绝越界资源；导入第一版拒绝符号链接及特殊文件 |
| 文件过大或目录过深 | 限制文件数、单文件大小、总大小和目录深度，避免阻塞服务 |
| YAML 不安全解析 | 使用安全解析器，限制输入及解析复杂度，不执行自定义 YAML 对象 |
| 文件被替换 | 信任绑定实际来源和内容摘要；发生变化时重新确认，读取与执行前校验 |
| 权限提升 | `allowed-tools` 等声明不能自动授予工具权限 |
| 删除外部文件 | 只允许删除有管理归属记录且仍位于指定主目录中的 Skill |
| Markdown 预览 | 复用安全渲染机制，不执行内嵌 HTML 或脚本 |

对本地导入和资源访问，应采用与现有文件安全模块一致的路径校验及抗竞态方式；不只依赖字符串前缀判断。项目 Skill 还应遵守现有工作空间信任策略。

## 12. 开发计划与验收标准

### Phase 1：核心运行闭环

- 实现标准 SKILL.md 解析及元数据校验。
- 实现全局/项目目录发现、同名优先级和内存 Registry。
- 实现信任校验、调用策略和 `load_skill` 工具。
- 集成 Context Builder、手动加载与自动加载。
- 实现任务级去重及上下文压缩后的恢复。

验收：将一个标准 Skill 目录手动放入全局或项目目录，Agent 能发现并按描述自动加载；通过结构化 Skill ID 也能手动加载，普通任务不读取不相关 Skill 正文。

### Phase 2：前端与本地导入

- 增加 Skills 设置列表页、详情页和刷新操作。
- 增加调用策略、信任确认和只读预览。
- 复用本地目录选择，实现预扫描、导入和受控移除。
- 集成 `/` 菜单、Skill 标签及聊天请求字段。

验收：用户不需要手动编写配置，可选择本地 Skill 目录并导入；输入 `/` 后能搜索、选择并成功执行该 Skill。

### Phase 3：测试与边界完善

- 验证非法 YAML、缺失字段、名称不匹配、同名冲突与工作空间隔离。
- 验证禁用、仅手动、未信任与文件变更后的加载行为。
- 验证重复加载、任务恢复、压缩后指令恢复及多 Skill 选择。
- 验证符号链接、越界路径、超大文件、导入失败回滚和外部目录移除限制。
- 验证 `/` 与既有系统命令冲突，以及普通路径、URL 和代码输入不被误识别。

验收：上述场景通过单元测试和集成测试；不需要联网安装、额外服务或监控组件即可完成 Skills 使用闭环。

## 13. 最终设计决策

| 设计项 | 方案 |
| --- | --- |
| 文件规范 | Agent Skills 开放规范 |
| 接入方式 | 本地目录发现与本地导入 |
| 全局目录 | `~/.codeharness/skills/` |
| 项目目录 | `<workspace>/.agents/skills/` |
| 手动调用 | `/skill-name`，集成现有斜杠命令菜单 |
| 自动调用 | 当前 LLM 根据元数据判断 |
| 加载工具 | `load_skill` |
| 加载策略 | 元数据 → 完整指令 → 资源按需读取 |
| 执行方式 | 复用 Agent Loop 与现有工具权限 |
| 状态存储 | 本地文件 + 现有配置/会话状态 + 内存缓存 |
| 前端 | 设置列表页、详情页、本地导入、聊天选择器 |
| 内置 Skills | 无 |
| 在线安装、监控 | 不提供 |

## 14. 实现前需要核对的现有接口

本设计根据已知的 CodeHarness 架构和本次需求制定，未直接检查最新源码，也未执行实际集成测试。以下内容属于建议，开发时应优先与现有实现对齐：

- Python 包所在目录、API 路由与现有配置格式。
- 现有工作空间目录选择、信任管理和文件工具的授权边界。
- 现有斜杠命令、聊天消息结构、任务续接与上下文压缩接口。
- 主目录、兼容目录优先级以及任务级激活生命周期是本设计的默认选择；若现有项目已有统一约定，以不破坏既有行为为原则调整。

参考规范：[Agent Skills Specification](https://agentskills.io/specification)。本文不要求与其他 Coding Agent 的专属扩展完全兼容。
