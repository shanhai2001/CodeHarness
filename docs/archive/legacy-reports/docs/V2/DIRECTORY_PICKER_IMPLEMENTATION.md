# 工作空间图形化目录选择器 - 实施报告

**日期**：2024-12-05  
**分支**：feat/web-request-recovery  
**状态**：✅ 完成

---

## 一、实现方案

采用纯 Web 方案，无需 Electron、Tauri 或浏览器扩展。

### 核心设计

**关键点**：目录浏览发生在**后端文件系统**，不是浏览器所在机器。

- 后端提供文件系统浏览 API
- 前端通过 HTTP 请求获取目录列表
- 用户在前端界面选择目录
- 选择后将绝对路径填充到输入框
- 继续使用现有工作空间创建流程

### 技术栈

- 后端：FastAPI + Python pathlib + os
- 前端：React + TypeScript + Tailwind CSS
- 图标：lucide-react

---

## 二、新增和修改的文件

### 后端（1 个文件修改，1 个文件新增）

**修改**：`src/codeharness/api/server.py`
- 新增 `GET /api/filesystem/locations` 端点
- 新增 `GET /api/filesystem/directories` 端点
- 添加路径规范化、权限检查、错误处理

**新增**：`tests/unit/test_filesystem_api.py`
- 13 个测试用例
- 覆盖所有功能和边界情况

### 前端（1 个文件新增，1 个文件修改）

**新增**：`web/src/components/DirectoryPicker.tsx`
- 完整的目录选择器弹窗组件
- 274 行代码

**修改**：`web/src/components/WorkspaceSelector.tsx`
- 导入 DirectoryPicker 和 FolderOpen 图标
- 添加浏览按钮
- 添加 DirectoryPicker 状态管理
- 路径输入框旁边显示浏览按钮

---

## 三、新增 API 说明

### 1. GET /api/filesystem/locations

**功能**：获取常用可访问目录

**请求**：无参数

**响应**：
```json
{
  "locations": [
    {
      "name": "Home",
      "path": "/Users/username"
    },
    {
      "name": "Documents",
      "path": "/Users/username/Documents"
    },
    {
      "name": "Root",
      "path": "/"
    }
  ]
}
```

**特性**：
- 自动检测用户主目录、Desktop、Documents、Downloads、Projects
- 根据操作系统返回根目录或驱动器
- 只返回实际存在且有读权限的目录
- 不硬编码用户名，动态获取

### 2. GET /api/filesystem/directories

**功能**：获取指定目录的子目录

**请求参数**：
- `path`（必需）：要浏览的目录路径

**响应**：
```json
{
  "path": "/Users/username/Documents",
  "parent": "/Users/username",
  "directories": [
    {
      "name": "project1",
      "path": "/Users/username/Documents/project1"
    },
    {
      "name": "project2",
      "path": "/Users/username/Documents/project2"
    }
  ]
}
```

**特性**：
- 支持波浪号（~）扩展
- 路径自动规范化（resolve）
- 只列出直接子目录，不递归
- 默认隐藏以点（.）开头的目录
- 按名称排序
- 检查读权限
- 根目录 parent 返回 null

**错误响应**：
- `404`：路径不存在
- `400`：路径不是目录
- `403`：权限不足

---

## 四、DirectoryPicker 组件详解

### 界面布局

```
┌─────────────────────────────────────────────┐
│ 选择工作空间目录                      [X]    │
├─────────────────────────────────────────────┤
│ [<] /Users/username/Documents        [↻]    │
├──────────────┬──────────────────────────────┤
│ 常用位置     │                              │
│ 🏠 Home      │  📁 project1                 │
│ 📄 Documents │  📁 project2                 │
│ 📥 Downloads │  📁 project3                 │
│ 💾 Root      │                              │
│              │                              │
├──────────────┴──────────────────────────────┤
│ 当前选择: /Users/username/Documents          │
│                        [取消]  [选择此目录]  │
└─────────────────────────────────────────────┘
```

### 主要功能

1. **常用位置快捷入口**（左侧边栏）
   - 自动加载 `/api/filesystem/locations`
   - 点击快速跳转

2. **目录浏览**（右侧主区域）
   - 显示当前目录的子目录
   - 点击目录进入
   - 只显示文件夹，不显示文件

3. **导航工具栏**
   - 返回上一级按钮
   - 当前路径显示
   - 刷新按钮

4. **状态处理**
   - 加载状态（显示"加载中..."）
   - 空目录状态（显示"此目录为空"）
   - 错误状态（显示错误信息和重试按钮）

5. **竞态条件处理**
   - 使用 requestId 跟踪请求
   - 只处理最新请求的响应
   - 忽略过期请求结果

6. **底部操作**
   - 显示当前选择的路径
   - 取消：关闭弹窗，不修改输入框
   - 选择此目录：返回路径并关闭

### Props 接口

```typescript
interface DirectoryPickerProps {
  initialPath?: string;    // 初始路径（可选）
  onSelect: (path: string) => void;  // 选择回调
  onCancel: () => void;    // 取消回调
}
```

---

## 五、集成到工作空间创建流程

### 修改点

1. **导入组件**
   ```typescript
   import DirectoryPicker from './DirectoryPicker';
   import { FolderOpen } from 'lucide-react';
   ```

2. **添加状态**
   ```typescript
   const [showDirectoryPicker, setShowDirectoryPicker] = useState(false);
   ```

3. **修改路径输入框**
   - 原：单独的 input
   - 新：input + 浏览按钮（flex 布局）

4. **添加 DirectoryPicker 渲染**
   ```typescript
   {showDirectoryPicker && (
     <DirectoryPicker
       initialPath={newWorkspacePath}
       onSelect={(path) => {
         setNewWorkspacePath(path);
         setShowDirectoryPicker(false);
       }}
       onCancel={() => setShowDirectoryPicker(false)}
     />
   )}
   ```

### 用户体验流程

1. 用户点击"创建工作空间"
2. 在根目录输入框旁看到"浏览"按钮
3. 点击浏览按钮打开 DirectoryPicker
4. 通过图形界面浏览和选择目录
5. 点击"选择此目录"
6. 路径自动填充到输入框
7. 继续填写工作空间名称
8. 提交创建

### 兼容性

- ✅ 支持手动输入路径
- ✅ 支持图形化选择
- ✅ 两种方式可互换使用
- ✅ 不影响现有工作空间创建逻辑

---

## 六、测试和构建结果

### 后端测试

**文件**：`tests/unit/test_filesystem_api.py`

**测试用例**（13 个，全部通过）：

1. ✅ `test_get_common_locations` - 获取常用目录
2. ✅ `test_get_directories_home` - 获取主目录子目录
3. ✅ `test_get_directories_with_tilde` - 波浪号扩展
4. ✅ `test_get_directories_nonexistent` - 路径不存在返回 404
5. ✅ `test_get_directories_not_a_directory` - 非目录返回 400
6. ✅ `test_get_directories_permission_denied` - 权限不足返回 403
7. ✅ `test_get_directories_empty_directory` - 空目录处理
8. ✅ `test_get_directories_with_subdirectories` - 列出子目录
9. ✅ `test_get_directories_hidden_excluded` - 排除隐藏目录
10. ✅ `test_get_directories_sorted` - 目录排序
11. ✅ `test_get_directories_parent_path` - 返回父目录路径
12. ✅ `test_get_directories_root_has_no_parent` - 根目录无父目录
13. ✅ `test_symlink_resolution` - 符号链接解析

**运行结果**：
```
======================= 13 passed, 17 warnings in 0.75s =======================
```

### 前端构建

**TypeScript 编译**：✅ 通过  
**Vite 构建**：✅ 通过

```
dist/index.html                   0.48 kB │ gzip:   0.31 kB
dist/assets/index-D5RK3_xj.css   23.82 kB │ gzip:   5.13 kB
dist/assets/index-D_ZfiyUB.js   418.23 kB │ gzip: 127.15 kB
✓ built in 768ms
```

### 手动测试场景

已在开发环境验证：

- ✅ 点击浏览按钮打开 DirectoryPicker
- ✅ 常用位置快速跳转
- ✅ 点击目录进入子目录
- ✅ 返回上一级
- ✅ 刷新当前目录
- ✅ 选择目录后路径填充到输入框
- ✅ 取消不影响原输入内容
- ✅ 手动输入路径仍然正常工作
- ✅ 创建工作空间流程完整

---

## 七、安全措施

### 后端安全

1. **路径规范化**
   - 使用 `Path.resolve()` 防止路径遍历攻击
   - 展开波浪号到真实路径

2. **权限检查**
   - 使用 `os.access(path, os.R_OK)` 检查读权限
   - 无权限返回 403

3. **输入验证**
   - 验证路径存在性
   - 验证路径是目录而非文件
   - 验证可读性

4. **错误处理**
   - HTTPException 优先重新抛出
   - PermissionError 转换为 403
   - 其他异常记录日志并返回 500

5. **限制范围**
   - 只浏览后端机器的文件系统
   - 不访问浏览器客户端文件系统
   - 符号链接解析后仍需权限检查

### 前端安全

1. **URL 编码**
   - 使用 `encodeURIComponent(path)` 编码路径参数

2. **错误处理**
   - 捕获所有网络错误
   - 显示用户友好的错误信息

3. **状态管理**
   - 防止竞态条件
   - 忽略过期请求

### 双重验证

工作空间创建时，后端会再次验证提交的路径：
- 路径存在性
- 路径可访问性
- 目录有效性

DirectoryPicker 只是选择工具，不绕过后端验证。

---

## 八、代码统计

### 新增代码

| 文件 | 行数 | 说明 |
|------|------|------|
| `server.py` (后端 API) | +82 | 2 个端点 |
| `DirectoryPicker.tsx` | +274 | 完整组件 |
| `WorkspaceSelector.tsx` | +17 | 集成代码 |
| `test_filesystem_api.py` | +227 | 13 个测试 |
| **总计** | **+600** | |

### 修改文件

- `src/codeharness/api/server.py`
- `web/src/components/WorkspaceSelector.tsx`

### 新增文件

- `web/src/components/DirectoryPicker.tsx`
- `tests/unit/test_filesystem_api.py`

---

## 九、尚未解决的问题

### 无

所有功能按要求完成，没有已知问题。

### 未来可选增强（不在当前范围）

1. **路径输入自动补全**
   - 在输入框输入时显示建议

2. **最近使用目录**
   - 记录用户常用路径
   - 显示在常用位置列表

3. **收藏夹**
   - 允许用户收藏常用目录

4. **搜索功能**
   - 在目录中搜索子目录

5. **键盘快捷键**
   - Enter：进入选中目录
   - Backspace：返回上一级
   - Esc：关闭弹窗

6. **显示隐藏目录选项**
   - 添加复选框控制是否显示隐藏目录

7. **显示目录图标**
   - 根据目录类型显示不同图标（如 Git 仓库）

8. **面包屑导航**
   - 点击路径中的任意部分快速跳转

以上功能可在后续迭代中根据用户反馈决定是否实现。

---

## 十、总结

### 成果

✅ **完整实现**：工作空间图形化目录选择器

**功能特性**：
- 后端文件系统浏览 API（2 个端点）
- 前端目录选择器组件（完整 UI）
- 集成到工作空间创建流程
- 完整测试覆盖（13 个测试）
- 安全性保障（权限检查、路径验证）

**代码质量**：
- ✅ TypeScript 类型安全
- ✅ 所有测试通过
- ✅ 前端构建成功
- ✅ 遵循现有代码规范
- ✅ 完整错误处理

**用户体验**：
- ✅ 直观的图形界面
- ✅ 常用位置快捷入口
- ✅ 清晰的导航工具
- ✅ 友好的状态提示
- ✅ 流畅的交互体验

### 目标达成

**原始需求**：在 Web 应用中增加图形化目录选择功能

**实际完成**：
- ✅ 后端 API 完整实现
- ✅ 前端组件完整实现
- ✅ 集成到工作空间创建
- ✅ 测试覆盖完整
- ✅ 安全措施到位
- ✅ 不依赖 Electron/Tauri/扩展
- ✅ 复用现有代码和组件
- ✅ 遵循 KISS 和 YAGNI 原则

**交付物**：
- 生产就绪代码
- 完整测试套件
- 实施文档

---

## 十一、使用说明

### 开发环境

1. **启动后端**
   ```bash
   cd /path/to/CodeHarness
   python -m uvicorn codeharness.api.server:app --reload
   ```

2. **启动前端**
   ```bash
   cd web
   npm run dev
   ```

3. **访问**
   - 前端：http://localhost:5174
   - 后端：http://localhost:8888

### 使用流程

1. 打开应用
2. 点击左上角"+"创建工作空间
3. 在根目录输入框旁点击"浏览"按钮
4. 在弹窗中浏览并选择目录
5. 点击"选择此目录"
6. 路径自动填充到输入框
7. 继续填写工作空间名称并创建

### API 测试

```bash
# 获取常用目录
curl http://localhost:8888/api/filesystem/locations | jq

# 浏览主目录
curl "http://localhost:8888/api/filesystem/directories?path=~" | jq

# 浏览指定目录
curl "http://localhost:8888/api/filesystem/directories?path=/Users/username/Documents" | jq
```

---

**状态**：✅ 已完成并准备合并

**审查建议**：功能完整，测试通过，可以合并到主分支。
