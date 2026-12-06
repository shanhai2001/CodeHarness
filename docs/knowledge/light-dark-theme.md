# 浅色与深色主题

## 背景

Web 界面原先只有浅色样式，且组件大量使用固定的 Tailwind 任意值颜色。仅修改根背景会让输入框、菜单、设置弹窗和状态徽标继续显示浅色，造成局部刺眼和低对比度。

## 实现

- 根元素使用 `data-theme="light|dark"` 表示当前主题，并同步设置 CSS `color-scheme`。
- `main.tsx` 在 React 渲染前读取 `localStorage` 并应用主题，避免刷新时先显示浅色页面。
- 主题偏好存储在 `localStorage` 的 `codeharness.theme` 键中；存储不可用时仍允许当前会话内切换。
- `theme.css` 集中覆盖固定颜色的 Tailwind 工具类，将应用背景、次级表面、输入框、菜单、弹窗、边框、正文和状态提示映射为深色表面；交互状态单独覆盖 hover 和 focus。
- 通用设置页使用带 `role="radiogroup"`、`role="radio"` 和 `aria-checked` 的原生按钮实现主题选择，避免不可见的原生 radio 样式。

## 验证

- 浅色和深色可双向切换，根元素、`color-scheme` 与 `localStorage` 同步更新。
- 刷新后保持所选主题。
- 主界面、模型菜单、设置通用页、供应商列表和供应商详情均使用深色表面。
- 1280px 桌面和 390px 移动视口均正常显示，页面没有横向溢出。
- 前端 lint、type-check、生产构建通过，浏览器控制台没有运行错误。

## 维护提示

新增组件时应优先复用现有语义颜色或为浅色和深色同时定义前景、背景和边框。若必须使用新的固定 Tailwind 任意值颜色，需要在 `theme.css` 中补充对应深色映射，并检查 hover、focus、disabled、错误和成功状态。
