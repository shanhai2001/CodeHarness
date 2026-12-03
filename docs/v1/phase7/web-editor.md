# Web 可视化编排、交互与状态管理
继续独立 codeharness-web：React/TS/Vite、shadcn/ui、TanStack Query、原 REST/SSE。新增 React Flow (`@xyflow/react`) 作为画布渲染、节点、端口、连线、缩放与拖拽；版本锁定需 PoC，不把 React Flow JSON 当后端 DSL。

```text
┌──────────────┬─────────────────────────────┬───────────────────┐
│ 工作流/模板   │  Draft v3   校验 保存 发布  │ 节点属性           │
│ 节点库        │   [需求分析 Agent]          │ Role / Model       │
│ Agent        │          ↓                  │ Prompt / Bindings  │
│ TaskGroup    │  ┌─ Loop (最多 5 次) ──┐    │ 输出字段与条件     │
│ AskUser      │  │ [问答] → [复核]     │    │ 权限 / 预算        │
│ Approval     │  └──────────┬──────────┘    │ 校验诊断           │
│ If / Loop    │         [TaskGroup]         │                   │
│ Parallel     │              ↓              │                   │
│ Sequence     │          [审查]              │                   │
└──────────────┴─────────────────────────────┴───────────────────┘
```
页面：`/workflows` 列表、`/workflows/:id/edit` 草稿画布、`/workflows/:id/revisions/:rev` 只读定义、`/workflow-runs/:id` 运行视图。节点库、属性面板、结构化条件编辑器、角色选择器、输入表单、诊断列表、版本记录、模板导入导出。提供 YAML/JSON 文本编辑/预览与结构视图，代码和画布共享 canonical AST，互相转换；布局只存坐标/折叠/viewport，移动不改变语义。画布编辑操作转换为 AST command（insert/move/remove/connect in sequence, add branch, wrap loop/if）；拒绝任意跨容器连线、任意回边和隐式 join。删除容器确认影响范围；撤销/重做只作用于草稿，发布后生成新草稿。后端返回诊断关联 node_id 和 pointer。提供键盘可访问的树形编辑替代拖拽。

## 状态与可靠性
Draft AST 本地 reducer、undo stack 有界，保存使用 If-Match，409 展示冲突并允许重新加载/导出本地草稿，不自动覆盖。发布成功才显示 revision，执行固定 revision；未保存草稿不得假装已运行。TanStack Query 管理服务器状态，运行事件复用 V0.5 projection reducer，按 connectionEpoch/workspace/workflow_run_id 隔离。workflow SSE 展示整体状态，选中 child 才订阅细粒度 Run/TaskGroup 流，限制连接数。断线重连、去重、缺口、过期游标按 V0.5 处理。运行图节点显示状态/轮次/attempt、预算、错误、待答；循环折叠按轮次展开，不能只显示最后一轮覆盖历史。选择节点打开已有 Agent 对话、TaskGroup 看板、Diff 与 artifact。人工中心按 scope 路由正确 resume endpoint。取消显示请求中直到服务确认。正在执行的版本只读，不允许画布编辑改变该次执行。

认证 Token 仅内存，刷新重新认证；无任意 remote URL，沿用安全连接配置；Markdown 安全渲染、CSP、日志脱敏。后端真实契约发布后前端生成类型；不为缺失接口伪造成功。旧服务 capability 不支持 workflow 时隐藏入口，普通 Chat 正常。前端仓独立分支，core 先发布契约，双仓分别测试、人工合并。
