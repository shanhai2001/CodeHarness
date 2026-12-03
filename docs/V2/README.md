# CodeHarness 设计文档 V2

## 简化说明

V2 是对 V1 设计的精简版本,移除了过度设计部分,专注于核心需求和可验证的功能。

### V1 → V2 主要简化

1. **移除过早优化** - 删除未验证的性能假设和平台特定实现细节
2. **聚焦 V0.1** - 只保留首版必需功能,延后远期规划
3. **简化安全模型** - 保留核心权限控制,移除过度详细的实现约束
4. **精简契约** - 只定义必需接口,不预设实现细节
5. **合并重复文档** - 125 个文件精简到约 15 个核心文档

## 文档结构

```
V2/
├── README.md                    # 本文件
├── SIMPLIFICATION.md            # V1→V2 简化对比详解
├── ROADMAP.md                   # 完整版本路线图 (V0.1-V0.7)
├── requirements.md              # 产品需求 (精简版)
├── architecture/
│   ├── overview.md             # 架构概览 (5 层架构)
│   ├── interfaces.md           # 核心接口定义
│   └── decisions.md            # 关键架构决策
├── design/
│   ├── agent-runtime.md        # Agent 运行时设计
│   ├── workspace.md            # 工作空间与工具
│   ├── persistence.md          # 数据持久化
│   └── security.md             # 安全模型 (精简版)
└── phases/                      # 各阶段设计
    ├── v0.1/README.md         # Agent Runtime (基础)
    ├── v0.2/README.md         # 上下文工程与记忆
    ├── v0.3/README.md         # Skill/MCP/Hook 扩展
    ├── v0.4/README.md         # 服务化与 API
    ├── v0.5/README.md         # Web UI
    ├── v0.6/README.md         # 多 Agent 协作
    └── v0.7/README.md         # 工作流引擎
```

## 核心原则

1. **需求驱动** - 只设计已确认的需求,不猜测未来
2. **可验证性** - 每个设计点都能被测试验证
3. **简单优先** - 优先选择简单方案,复杂度需要充分理由
4. **迭代演进** - 保留扩展点,但不提前实现

## 阅读顺序

### 首次阅读
1. [产品需求](requirements.md) - 了解要做什么
2. [架构概览](architecture/overview.md) - 理解整体结构
3. [核心接口](architecture/interfaces.md) - 掌握关键抽象
4. [架构决策](architecture/decisions.md) - 了解关键选择
5. [V0.1 计划](phases/v0.1/README.md) - 查看首个版本实施路径

### 了解完整路线
6. [版本路线图](ROADMAP.md) - V0.1 到 V0.7 的完整规划
7. [各阶段详细设计](phases/) - 按需查看后续版本设计

### 实施时参考
- [设计文档](design/) - 查看具体模块设计
- [简化说明](SIMPLIFICATION.md) - 理解 V1→V2 的改进
