# Git 私有副本丢失仓库配置导致状态偏差

- 分类：可靠性与安全边界
- 模块 / 关键词：Workspace、Git、core.filemode、info/exclude、换行
- 日期 / 适用版本 / 环境：2026-12-01，P1-03，macOS ARM64，本机 Git
- 状态：verified（限下述测试范围）
- 关联工作包及文件：P1-03，`src/codeharness/workspace/git_snapshot.py`

## 现象与影响

为隔离不可信配置而创建的 Git 私有副本，如果完全丢弃源仓库配置和忽略规则，可能把未修改文件错误报告为修改，或把被忽略文件报告为未跟踪。

## 复现步骤和证据

本机在临时仓库提交普通文件，将 `core.filemode` 设为 `false` 并增加文件执行位；原仓库 `git status --porcelain` 为空，旧适配器返回 ` M f`。独立审查进一步指出 `core.symlinks=false`：已跟踪的符号链接以普通文件形式检出时，原仓库状态为空，旧副本误报 ` T link`。另以仓库 `info/exclude` 和 `core.autocrlf=true` 构造对照案例。

## 根因

旧副本使用全新的默认 Git 配置且不复制仓库忽略规则；Git 会因此采用与源仓库不同的文件模式和忽略语义。

## 解决方案与取舍

仅将解析并校验后的安全选项写入新配置，复制仓库内属性和忽略规则；外部配置引用与自定义过滤器明确拒绝。安全审查还发现将副本设为 HOME 会使项目的 `.config/git/ignore` 和 `attributes` 成为用户级规则；实测可隐藏未跟踪文件，故 HOME 与 XDG 配置目录改为独立私有空目录。仍不读取全局或系统配置，也不执行外部 diff、过滤器或分页器。跨文件副本不是一致快照。

## 验证命令及真实结果

`.venv/bin/pytest -q`：209 项通过；Python 3.10.22 临时环境完整测试 209 项通过；`.venv/bin/ruff check .` 与 `.venv/bin/ruff format --check src tests`：通过。对照测试位于 `tests/unit/test_workspace_git.py`。

## 预防措施与回归测试

新增测试直接比较源仓库与副本的 status，并覆盖文件模式、换行和忽略规则；不可安全复现的配置不静默回退。

## 适用范围、限制及相关文档

只覆盖本机版本 0 仓库及测试的配置，不证明全部 Git 配置或文件系统语义等价；相关限制见 `docs/design/security.md`。

## 失败尝试

完全替换源仓库配置是安全隔离的初版方案；上述复现证明它会改变文件模式判断，因而增加有限白名单和明确拒绝规则。

## 预防与生命周期

已通过回归测试和安全设计说明记录；未来支持更多 Git 配置时需重新验证语义及可执行扩展边界。
