# Skill 系统详细设计

## 选型
采用 Agent Skills 开放规范的 SKILL.md，参考官方 [规范](https://agentskills.io/specification) 与 [仓库](https://github.com/agentskills/agentskills)。复用 YAML 安全解析与官方校验工具（若锁定版本可用）；不自创 Skill DSL，不引入完整 Claude/Codex Harness。兼容文件格式不等于兼容所有客户端私有指令。

## 目录与发现
- 全局 `~/.codeharness/skills/<name>/SKILL.md`；兼容路径 `.agents/skills/` 与可选 `.codeharness/skills/` 仅在用户授权的工作区显式启用；不自动扫描 `.claude`、`.codex`、父目录或用户所有文件。
- 默认只发现已授权根目录；信任记录包含来源、canonical root、内容清单 digest、workspace scope。项目 Skill 不能覆盖同名全局 Skill：冲突拒绝并提示显式选择；内部 ID 为 scope/source/name。
- 不自动安装 Git 仓库、不联网、不运行 scripts。导入本地目录需预览内容、大小、来源；拒绝符号链接逃逸、特殊文件、隐藏凭据、超限深度和文件数。建议 100 个 Skill、单文件 256 KiB、总目录 10 MiB，上限可由可信配置调小。解析 YAML safe loader，拒绝重复键、自定义 tag、别名/递归资源炸弹；校验名称与目录一致。

```markdown
---
name: code-review
description: Review code changes and identify correctness and regression risks.
metadata:
  version: "1.0"
---
# Code review
先读取 diff，再检查测试和错误处理。需要时读取 references/checklist.md。
```
必需字段 name、description；name 1–64 ASCII 小写字母数字和连字符，不首尾连字符或连续连字符；description 非空且 ≤1024 字符；可选 license、compatibility、metadata、allowed-tools 等按规范校验。allowed-tools 是声明，不得提升 CodeHarness 的实际权限。未知扩展字段不得解释为可执行命令。

## 渐进式加载
L1：ContextProvider 仅提供名称、描述、来源和 skill_id；预算不足优先显示用户显式选择及相关候选，给出省略提示。L2：用户 `/skill use <id>` 或模型 `activate_skill(skill_id)` 激活已授权 Skill；返回 SKILL.md 正文及来源/digest，记录 active skill IDs。L3：`read_skill_resource(skill_id, relative_path)` 读取 references/assets 中的有界文件；禁止绝对路径、..、跨根及隐式远程下载。二进制只按已支持内容类型返回，否则 artifact/UNSUPPORTED。

脚本不在激活时执行。若 Skill 指示运行脚本，只有 trusted 模式、显式宿主执行授权、正常 ToolExecutor 审批与审计均满足才可调用现有 Shell 工具；无隔离时不宣称安全。脚本内容变动必须重新授权。Skill 不能自动注册 Hook/MCP、修改配置、读取密钥或改变系统提示优先级。

## 数据与状态
SkillDescriptor(skill_id,name,description,source,root_ref,digest,compatibility,trust_state)；ActiveSkill(skill_id,digest,activated_at,content_ref)。digest 使用排序后的相对路径和文件 SHA-256 组成清单，拒绝逃逸；读取时核对内容并使用同一已验证字节，减少 TOCTOU。活跃 Skill 指令作为低于系统/用户规则的有来源上下文，不伪装成 system。run 中固定版本；更新、撤销、恢复时检测变化，拒绝旧审批继续使用新内容。恢复保留激活引用但重新验证授权与 digest，缺失时显式提示重新确认或停止相关任务。压缩不能将 Skill 中的低信任指令提升成可信摘要。

## CLI 建议
`codeharness skills list/show/validate/enable/disable`；交互 `/skills`、`/skill use <id>`。仅 enable/disable 改可信配置，用户主动发起；JSONL 模式用结构化结果，无交互时遇到待审批进入现有 WAITING_USER。实际命名与 V0.1 CLI 核对。

## 测试
标准样例与第三方公开 Skill 的脱敏 fixture；非法 YAML、同名冲突、路径穿越、符号链接替换、资源上限、脚本不会自动启动、内容修改撤销授权、压缩/重启后的引用恢复、无关 Skill 正文不进入 prompt。至少两个真实兼容 Skill（例如 code-review 与 ce-compound 的非执行部分，需核对许可和依赖）进行手动验收；不承诺 ce-compound 所有客户端私有工具可用。
