# CodeHarness Web UI

Web界面，用于通过浏览器使用 CodeHarness AI 编程助手。

## 技术栈

- **React 18** - UI 框架
- **TypeScript** - 类型安全
- **Vite** - 构建工具
- **Tailwind CSS** - 样式框架
- **Zustand** - 状态管理
- **React Query** - 数据获取
- **Lucide React** - 图标库

## 功能特性

### ✅ 已实现

- 工作空间创建、选择和会话历史浏览
- 会话搜索、浏览器本地置顶
- Markdown 消息、代码复制和浏览器朗读
- 响应式设计
- 错误处理

### 🚧 待实现（需要后端支持）

- Agent 执行和 SSE 流式响应（当前发送请求返回 503）
- 文件浏览器
- 任务状态显示
- 代码编辑器集成

## 开发

### 安装依赖

```bash
pip install -e '.[api]'
cd web
npm install
# 或
pnpm install
```

### 启动开发服务器

先在项目根目录启动后端：

```bash
python -m uvicorn codeharness.api.server:app --host 127.0.0.1 --port 8888
```

然后在 `web` 目录启动前端：

```bash
npm run dev
# 或
pnpm dev
```

前端将在 http://localhost:5173 启动。

### 输入框中的模型与思考强度

输入框显示后端当前配置的模型。要提供更多模型或思考强度，可在后端环境变量中声明同一个 OpenAI 兼容接口实际支持的选项，例如：

```bash
export CODEHARNESS_MODEL__CHOICES='[{"id":"your-model-id","reasoning_efforts":["low","medium","high"]}]'
```

将示例 ID 替换为提供商实际提供的模型 ID；所有选项使用同一个后端 API 地址和凭据。可声明的强度为 `low`、`medium`、`high`、`xhigh`；未声明强度的模型使用模型默认值。声明了思考强度的模型请求不会传入 `temperature`。配置变更后需重启后端；进行中的运行继续使用创建时的模型和强度。应只声明该提供商的 Chat Completions 接口实际支持工具调用和相应 `reasoning_effort` 的模型与选项。

### 构建生产版本

```bash
npm run build
# 或
pnpm build
```

构建输出在 `dist/` 目录。

### 类型检查

```bash
npm run type-check
```

### Lint

```bash
npm run lint
```

## 项目结构

```
web/
├── src/
│   ├── components/        # React 组件
│   │   ├── ChatContainer.tsx
│   │   ├── MessageList.tsx
│   │   └── WorkspaceSelector.tsx
│   ├── services/          # API 服务
│   │   └── api.ts
│   ├── store/             # Zustand 状态管理
│   │   └── index.ts
│   ├── types/             # TypeScript 类型
│   │   └── index.ts
│   ├── App.tsx            # 主应用组件
│   ├── main.tsx           # 入口文件
│   └── index.css          # 全局样式
├── public/                # 静态资源
├── index.html             # HTML 入口
├── package.json
├── tsconfig.json
├── vite.config.ts
└── tailwind.config.js
```

## 与后端集成

前端通过 Vite 代理连接到后端 API：

```typescript
// vite.config.ts
export default defineConfig({
  server: {
    proxy: {
      '/api': {
        target: 'http://localhost:8080',
        changeOrigin: true,
      },
    },
  },
});
```

确保后端服务在 `http://localhost:8080` 运行。

## API 端点

前端调用以下 API 端点：

- `GET /api/workspaces` - 获取工作空间列表
- `POST /api/workspaces` - 创建工作空间
- `GET /api/workspaces/{id}/sessions` - 获取会话列表
- `POST /api/workspaces/{id}/runs` - 创建运行
- `GET /api/workspaces/{id}/runs/{run_id}` - 获取运行状态
- `GET /health` - 健康检查

## 状态管理

使用 Zustand 进行状态管理：

```typescript
const {
  workspaces,
  currentWorkspace,
  messages,
  addMessage,
  isLoading,
} = useAppStore();
```

## 组件说明

### App.tsx
主应用组件，包含布局和路由。

### ChatContainer.tsx
聊天容器，处理消息发送和显示。

### MessageList.tsx
消息列表组件，展示对话历史。

### WorkspaceSelector.tsx
工作空间和会话选择器。

## 样式

使用 Tailwind CSS 进行样式设计：

- 响应式布局
- 自定义滚动条
- 代码块高亮
- 渐变背景

## 浏览器支持

- Chrome/Edge (最新版)
- Firefox (最新版)
- Safari (最新版)

## 许可证

与 CodeHarness 主项目相同。
