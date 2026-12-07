# Skills 运行时信任与资源访问

## 现象

全局 Skill 在设置页显示“可用”，但绑定工作空间的聊天读取
`skill://<name>/<path>` 时返回“Skill 尚未确认信任”。自动调用
`load_skill` 后，模型还可能误选 `read_tool_result`，或因为返回的资源
只是相对路径而不知道应使用 `read_file`。

## 根因

1. Registry 为全局 Skill 生成 ID 时错误地带上了当前 `workspace_id`。
   管理页按无工作空间服务确认信任，工作空间运行时却得到另一个 ID，
   因而找不到同一份信任记录。
2. `load_skill` 的模型可见结果只列相对资源名，没有明确映射为
   `skill://<name>/<path>`。
3. `read_tool_result` 已注册为内部只读工具，但不在 ToolExecutor 的
   只读授权白名单中，任何调用都会被拒绝。

## 修复

- 全局 Skill 的内部 ID 只由作用域、稳定来源路径生成；工作空间 ID 仅
  参与项目 Skill 的 ID。
- `load_skill` 结果中的每个资源都生成可直接传给 `read_file` 的
  `skill://` 地址，并说明它们不是 offloaded tool result。
- 将 `read_tool_result` 加入只读工具授权白名单。
- 增加跨工作空间全局 ID 稳定性、资源 URI、只读授权回归测试。

## 验证

- `pytest -q tests/unit/test_agent_skills.py tests/unit/test_skill_runtime.py tests/unit/test_skills_api.py`：
  `25 passed`。
- 全量后端：`474 passed, 1 skipped, 2 failed`；两项失败是本机
  `tiktoken` 对超长 `x` 输入估算差异的既有测试。
- Chrome 端到端：CodeHarness 工作空间自动调用
  `load_skill → read_file`，成功读取
  `skill://code-review-demo/references/checklist.md`，回答包含测试
  Skill 要求的固定标记，控制台无错误。

## 注意

调用 Skill 不等于授予额外工具权限。资源读取仍须经过 Skill 信任校验、
作用域解析和现有 FileSystem 路径边界；脚本执行继续遵循 Shell 审批。
