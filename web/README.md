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

- 三栏布局（工作空间、对话区、侧边栏）
- 工作空间和会话管理
- 实时聊天界面
- 消息历史显示
- 工具调用展示
- 响应式设计
- 错误处理

### 🚧 待实现（需要后端支持）

- SSE 流式响应
- 文件浏览器
- 任务状态显示
- 代码编辑器集成

## 开发

### 安装依赖

```bash
cd web
npm install
# 或
pnpm install
```

### 启动开发服务器

```bash
npm run dev
# 或
pnpm dev
```

前端将在 http://localhost:5173 启动。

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
