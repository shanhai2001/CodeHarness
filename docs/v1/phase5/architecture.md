# V0.5 Web UI 总体架构

目标：为 V0.4 本机 Agent Service 提供独立 React Web 客户端。不是新的 Agent Runtime，不实现多 Agent 调度、工作流画布、远程执行或企业认证。CLI 原生运行保持不变。后端唯一拥有 Run、权限、文件、记忆、模型、审批及持久化权威；浏览器仅负责操作与展示。

```mermaid
flowchart LR
 U[Browser React SPA] -->|REST / SSE| A[FastAPI V0.4]
 A --> S[AgentService]
 S --> R[LangGraph Runtime]
 R --> T[ToolExecutor / Hooks / Workspace]
 R --> M[Context / Mem0]
 S --> D[SQLite / EventStore]
 C[Standalone CLI] --> S
```
图表示共享代码而非两个宿主同时持有数据目录。浏览器关闭、刷新、换路由不取消 Run；服务端继续执行。Web 不能直接读 SQLite、Milvus、宿主文件或调用 LLM。保留单数据目录单宿主、单执行槽、回环监听。

## 仓库与依赖
```text
codeharness-web/
  AGENTS.md
  package.json
  pnpm-lock.yaml
  vite.config.ts
  tsconfig.json
  contracts/                 # 后端发布的 OpenAPI、事件 schema、manifest
  src/
    app/                     # 路由、Provider、错误边界
    pages/                   # 页面组合，不直接 fetch
    features/
      connection/ workspace/ sessions/ chat/ runs/
      interactions/ diff/ settings/ dashboard/
    shared/
      api/                   # generated types、REST client、error mapping
      events/                # SSE parser adapter、transport、validator
      ui/                    # shadcn 组件及主题
      lib/                   # 纯函数、格式化、安全 URL
    styles/
  tests/
    fixtures/ unit/ integration/ e2e/
  docs/                      # 前端进度、知识、ADR、操作说明
```
只创建当前工作包所需文件。features 之间通过公开入口和 shared 契约协作，禁止跨 feature 私有文件导入；generated 文件不可手改。页面不直接维护网络协议、事件排序和权限逻辑。core 仓库只允许经确认的契约补齐和静态资产可选发布适配，不移植前端源码。

## 数据流
REST 获取快照和发出命令；SSE 提供 run 内增量；query cache 保存服务器数据；stream projection 保存按 run/message/tool/interaction ID 归并的临时视图；页面将两者合成。服务端最终消息优先，不能将 delta 重复追加到完整消息。状态分为业务状态与连接状态；服务断线不是 run.failed。

## 启动门槛
P5-01 必须取得真实 V0.4 commit、OpenAPI、AgentEvent schema、已运行的服务和测试结果；未验收则只允许标注 mock 的 UI/契约实验，不宣称真实集成。V0.4 文档是草案，实际契约差异通过 ADR 和双仓库变更处理。
