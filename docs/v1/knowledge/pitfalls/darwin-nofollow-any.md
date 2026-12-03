# macOS 嵌套路径安全打开标志冲突

- 分类：框架陷阱
- 模块 / 关键词：Workspace、openat、O_NOFOLLOW、O_NOFOLLOW_ANY、O_RESOLVE_BENEATH
- 日期 / 适用版本 / 环境：2026-12-01；本机 macOS ARM64、Python 3.14.10。
- 状态：verified
- 关联工作包和文件：P1-03，`workspace/filesystem.py`，`tests/unit/test_workspace_read.py`。

## 现象与影响

本机对嵌套路径同时使用 `O_NOFOLLOW` 和 `O_NOFOLLOW_ANY` 时返回 `EINVAL`，导致合法嵌套文件无法读取。

## 复现步骤和证据

在临时目录调用目录描述符相对 `os.open`：`O_RESOLVE_BENEATH | O_NOFOLLOW_ANY` 可打开普通嵌套文件；再加入 `O_NOFOLLOW` 则返回 errno 22。此结论仅针对实测环境。

## 根因

上述标志组合在本机内核被拒绝；未进一步确认所有 macOS 版本的实现细节。

## 解决方案与取舍

嵌套读取使用 `O_NOFOLLOW_ANY` 和 `O_RESOLVE_BENEATH`，不叠加 `O_NOFOLLOW`；先实际探测内核是否拒绝根外解析和符号链接，不能验证时失败关闭。其他平台不因本机结果而自动启用该路径。

## 验证命令及真实结果

`pytest -q tests/unit/test_workspace_read.py` 通过，覆盖嵌套普通文件、符号链接逃逸、并发目录替换和内核约束被忽略时失败关闭；全套测试 109 项通过。

## 预防措施与回归测试

保留标志组合与失败关闭的真实文件系统测试；文件打开后外部内容并发变化不构成快照保证。

## 适用范围、限制及相关文档

上述 `open` 机制本身不证明后续写入安全。本机 SDK 的 `clonefile(2)` 另提供 `CLONE_RESOLVE_BENEATH` 和 `CLONE_NOFOLLOW_ANY`：2026-12-01 在临时目录实测普通嵌套克隆成功，符号链接路径返回 `ELOOP`，父目录逃逸返回 `ENOTCAPABLE`；嵌套新建使用这两个克隆标志并在运行时探测。`renameatx_np` 的 `RENAME_RESOLVE_BENEATH` 和 `RENAME_NOFOLLOW_ANY` 也在源、目标两侧实测并用于嵌套替换；目标目录交换对抗测试和嵌套 ACL、扩展属性保留测试通过。其他平台和文件系统不能由本机结果推断。[Apple open(2) 手册](https://developer.apple.com/library/archive/documentation/System/Conceptual/ManPages_iPhoneOS/man2/open.2.html) 描述标志。

## 失败尝试

首次组合 `O_NOFOLLOW` 与 `O_NOFOLLOW_ANY`，合法嵌套文件打开返回 `EINVAL`；移除前者后定向测试通过。

## 预防与生命周期

L1：本条经验；L3：回归测试。未引入强制规则或 Hook。未发现已安装并验证兼容的 ce-compound，使用手动模板。
