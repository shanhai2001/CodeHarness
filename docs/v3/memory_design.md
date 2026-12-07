# CodeHarness 长短期记忆系统设计

- 状态：首期已实现，集成与真实本地存储已验证
- 适用范围：CodeHarness Python 后端、Agent Runtime 与 Context Manager
- 核心选型：Pi Agent 的短期记忆与压缩设计 + Deep Agents 的工具结果转存设计 + Mem0 OSS 长期记忆 SDK

## 1. 设计目标与约束

当前实现已覆盖短期历史的持久化压缩、工具结果转存、Mem0 OSS + Qdrant Local 长期记忆、完成运行后的异步提取、作用域隔离、设置与管理 API，以及前端记忆设置。公开 Benchmark、跨进程多 worker 部署、复杂反思与知识图谱仍不在首期范围。

1. 保留现有 Agent Runtime、会话管理、数据库与模型供应商模块，不因引入记忆功能替换整个框架。
2. 用户只需启动 CodeHarness；不要求 Docker、独立 Mem0 Server、Qdrant Server 或其他记忆服务。
3. 只采用开源组件；允许配置 LLM 与 Embedding 模型，不强制使用商业记忆 API。
4. 原始会话历史与实际发送给模型的上下文分离；压缩不删除原始消息。
5. 实现跨会话记忆提取、更新、检索与隔离；优先保证编程任务连续性与记忆准确性。
6. 避免过度设计：先完成基本闭环，再根据实际评测增加高级检索、后台整合或会话分支等功能。

## 2. 技术选型

| 模块 | 选型 | 复用方式 |
|---|---|---|
| 短期记忆、会话管理 | CodeHarness + Pi Agent | 保留现有实现，借鉴 Pi 的会话组织与上下文重建 |
| 上下文压缩 | Pi Agent | 将核心策略与必要源码移植为 Python |
| 大型工具输出转存 | Deep Agents | 选择性移植 offloading 策略 |
| 长期记忆提取、更新、检索 | Mem0 OSS | Python SDK 进程内调用 |
| 会话及压缩记录 | 现有 SQLite | 扩展现有表或 Repository |
| 向量存储 | Qdrant Local | 通过 Mem0 配置本地持久化，无独立 Server |
| LLM 与 Embedding | 现有 Model Provider | 统一配置与适配 |
| 模型容量元数据 | models.dev | 复用已有接入；允许实际配置覆盖不准确元数据 |

### 2.1 选型依据

- Pi：面向 Coding Agent 的轻量级 Harness，具有清晰的压缩边界、滚动摘要、文件操作追踪、会话重建等设计。TypeScript 实现不适合直接 import 到 Python，因此移植核心逻辑，不引入 Node.js 或 Pi Runtime。
- Deep Agents：Python 实现，工具输出转存与历史归档机制有价值，但中间件依赖 LangChain/LangGraph，避免为此替换现有 Runtime。
- Mem0 OSS：独立 Python SDK，社区影响力较高，具有公开长期记忆评测与本地向量存储方案。它不替代完整会话管理或上下文压缩。
- Agno、ReMe、EverOS、OpenViking 等作为备选或设计参考，不在第一阶段引入。主要考虑 Runtime 耦合、部署方式、SDK 独立性及重复功能。

此前调研的 GitHub Star 近似快照：Pi 约 126k、Deep Agents 约 32k、Mem0 约 70k。此处仅保留历史调研量级，未重新查询实时数量，且项目热度不等同于记忆质量。Mem0 有 LoCoMo、LongMemEval 等公开评测；Pi 与 Deep Agents 尚无已确认的同条件短期记忆专项横向成绩。不同模型、数据集、版本与评判器下的分数不直接比较。

## 3. 总体架构

```mermaid
flowchart TD
    R[CodeHarness Agent Runtime] --> C[Context Manager]
    C --> S[Session Manager]
    C --> P[Context Compactor]
    C --> L[Long-term Memory Adapter]
    R --> O[Tool Result Offloader]
    S --> DB[(SQLite)]
    P --> DB
    O --> FS[本地文件系统]
    L --> M[Mem0 OSS Python SDK]
    M --> V[(Qdrant Local)]
    R --> W[进程内记忆处理任务]
    W --> L
    P --> MP[统一 Model Provider]
    M --> MP
```

上述模块是逻辑职责，并非必须拆分成独立服务或大量新类。优先在现有代码中增量扩展。

| 组件 | 职责 |
|---|---|
| Session Manager | 完整历史、工具调用与结果、会话恢复、已有任务状态 |
| Context Manager | 选择上下文内容、计算预算、决定压缩时机、组装模型请求 |
| Context Compactor | 安全切分、生成滚动摘要、记录压缩边界 |
| Tool Result Offloader | 将过大工具结果保存到本地，返回引用与有限预览 |
| Long-term Memory Adapter | 封装 Mem0 接口，统一作用域、错误处理及结果格式 |
| 记忆处理任务 | 触发跨会话记忆提取、失败重试、避免重复处理 |

## 4. 短期记忆设计

### 4.1 保存内容与职责

短期记忆以 session 为作用域，包括用户消息、助手消息、工具调用及结果、任务进度（复用现有状态结构）、历史压缩摘要。会话结束后可以持久化恢复，短期并不等于只保存在 RAM 中。

### 4.2 原始历史与上下文分离

原始记录始终保存在 SQLite；大型结果允许以不可变文件引用保存，确保可完整恢复。上下文是由原始记录、最新有效压缩记录与相关记忆派生的视图。

```text
完整历史：M1 M2 M3 M4 M5 M6 M7 M8 M9 M10
第一次压缩：Summary1 + M5 M6 M7 M8
第二次压缩：Summary2 + M8 M9 M10
Summary2 = summarize(Summary1 + M5 M6 M7)
```

上例仅示意边界，不表示实际保留固定条数。压缩记录成功持久化前不得切换上下文视图；失败时保留此前有效状态。

### 4.3 上下文压缩（参考 Pi）

触发方式：自动阈值、用户手动触发、供应商返回上下文超限后的有限重试。

设有效上下文容量为 W，预留空间为 R，预计本次输入为 T，则在 T > W - R 时触发压缩。R 应覆盖计划输出以及必要安全余量；若供应商单独规定输入/输出上限，也应分别遵守。T 必须包含系统指令、工具定义、记忆、消息和其他协议开销。优先使用实际 usage 与可用 tokenizer，估算不准时留安全余量。

初始策略可参考 Pi 的 reserveTokens=16384、keepRecentTokens=20000，但不能照搬到小窗口模型；应依据模型能力动态裁剪，确保近期保留预算与摘要预算均可容纳。不要求用户配置 Token Budget 页面。

```mermaid
flowchart TD
    A[组装当前候选上下文] --> B{超过有效预算?}
    B -- 否 --> H[调用模型]
    B -- 是 --> C[转存可无损移除的大型工具结果]
    C --> D{仍超过预算?}
    D -- 否 --> H
    D -- 是 --> E[寻找安全切分点]
    E --> F[旧摘要加待压缩历史生成新摘要]
    F --> G[持久化压缩记录并重新组装]
    G --> I{预算与协议校验通过?}
    I -- 是 --> H
    I -- 否 --> J[有限重试或明确报告无法容纳]
```

安全切分必须保持工具调用与对应结果完整，避免孤立 tool result；保留最新任务指令、近期消息、尚未完成的工具调用及必要协议结构。不要压缩正在执行且尚未结算的工具调用。摘要至少包含：任务目标与约束、已完成事项、待办与阻塞、关键决策、文件路径及修改状态、错误与已验证结果、下一步。摘要是数据，不提升为系统级指令。

建议压缩记录字段（按现有 schema 调整）：

| 字段 | 含义 |
|---|---|
| id / session_id | 标识与所属会话 |
| summary | 结构化摘要 |
| first_kept_message_id | 首条仍需保留原文的消息 ID |
| previous_compaction_id | 上次有效压缩记录，可空 |
| tokens_before / tokens_after | 压缩前后估算或实际统计，区分口径 |
| created_at / model_id | 时间与摘要模型 |

若现有系统支持会话分支，应将压缩记录关联到正确分支；第一阶段不强制新增会话树，避免扩大改造范围。

### 4.4 大型工具结果转存（参考 Deep Agents）

- 对终端输出、搜索结果等超大内容按阈值转存到 CodeHarness 管理的会话目录，不直接污染用户代码仓库。
- 保存原始内容、工具调用 ID、长度、摘要预览及文件引用；模型需要时通过现有受控文件读取工具分页读取。
- 错误信息、退出码、关键路径等保留在预览中；引用与原始工具调用必须对应。
- 已有文件读取结果也可复用稳定引用，但需要考虑文件后续修改；要恢复原始结果时必须保留快照。
- 保留目录访问边界，禁止任意路径遍历；清理策略与会话删除及保留策略联动。
- 不采用无法恢复原文的简单截断作为默认策略；必要的摘要仍属于有损操作。

## 5. 长期记忆设计

### 5.1 职责与分类

由 Mem0 OSS 实现事实提取、向量化、相关记忆检索、记忆更新/去重及持久化。CodeHarness 负责触发时机、作用域、安全策略、上下文注入和删除生命周期。

| 作用域 | 内容示例 |
|---|---|
| 用户级 | 编码偏好、常用构建工具、交互习惯 |
| 项目级 | 架构决策、构建测试命令、已验证的调试经验、项目约束 |
| 会话级 | 由短期记忆负责，第一阶段不重复写入 Mem0 的 run_id 记忆 |

不默认将整个代码仓库、原始日志、临时猜测、密钥或凭据作为长期记忆。长期记忆不替代 AGENTS.md 等显式项目指令，也不替代当前源码这一事实来源。

### 5.2 Mem0 接入

```bash
pip install mem0ai
```

示意代码（具体参数以锁定的 Mem0 版本为准）：

```python
from mem0 import Memory

# config 由 CodeHarness 根据已选 LLM、Embedding 与本地路径生成
memory = Memory.from_config(config)

memory.add(
    [{"role": "user", "content": "本项目统一使用 SQLite"}],
    user_id=scope_key,
    metadata={"source_session_id": session_id},
)
results = memory.search(query, user_id=scope_key, limit=5)
```

此代码用于说明调用边界，不是可独立运行的完整配置。通过稳定的内部用户 ID 和项目 ID 构造不同的 scope_key（例如编码后的 user:{id}:project:{id} 与 user:{id}:global），分别检索后合并；不得仅依靠模型生成的 project_id 或让 Agent 自由传入其他用户的作用域。使用何种 Mem0 metadata/filter API，以锁定版本的测试结果为准。

建议封装最小适配器：add/extract、search、update、delete、list。用户级与项目级的读写授权由宿主保证，而非仅依赖向量过滤。

### 5.3 模型配置与存储

- 使用 Mem0 OSS 本地模式，不接入商业 Memory API。
- Qdrant 使用显式本地持久化路径，不使用 URL 指向独立 Server；记忆历史数据库也使用应用数据目录。
- LLM 与 Embedding 从已有供应商配置选择，支持可用的 OpenAI-compatible 或其他受支持接口；对自有 Provider 的直接桥接能力需 PoC 验证，不能假定全部可无缝注入。
- 记忆提取模型默认可跟随当前模型，允许用户选择专用模型；Embedding 单独选择已支持的模型。
- Embedding 模型由 Models.dev 元数据筛选；Models.dev 不保证提供实际输出维度，因此用户选定模型后通过 OpenAI 兼容 Embeddings API 发送固定最小输入 `test`，以实际返回向量长度作为维度并持久化。探测失败不保存配置；更换模型、接口地址或实际维度时建立新索引或执行受控重建，避免不同向量空间混用。
- Qdrant Local 同一路径的并发实例/多 worker 限制需专项测试；初期采用一个拥有该存储的应用进程和共享实例，避免每个请求重新实例化。
- 核查 Mem0 默认遥测、出站网络、依赖版本及关闭方式；明确用户选择远程模型时记忆内容可能发送给该供应商。

### 5.4 写入与提取

1. 用户明确要求记住时，进行作用域判断与敏感内容过滤后写入。
2. 自动提取以完成的用户轮次或任务为触发点，不在每次工具调用时执行；对仍在执行的任务不提前当作已验证经验保存。
3. 从新增历史中选择有长期价值的内容，调用 Mem0 的提取及更新机制，保留来源会话/消息范围。
4. 在 CodeHarness 进程内异步执行，记录待处理、完成、失败状态；使用会话 ID + 已处理边界等幂等键避免重复入队。失败不阻塞主任务；重启可恢复未完成任务。
5. 第一阶段复用 Mem0 的更新与去重能力，不另建复杂的全局整合 Agent。遇到冲突时优先最新且已验证的信息，并允许用户修订或删除。

### 5.5 检索与注入

在新会话首轮或新的用户任务开始时，使用当前任务生成检索查询，分别检索用户级、项目级记忆，按相关性、时效性及预算去重筛选后注入。长任务中主题明显变化或 Agent 主动请求时可再次检索；不默认每个工具调用都进行向量检索。

注入内容应标注来源及作用域，并限制总 Token。若无足够相关记忆则不注入；不得把检索结果提升为 system instruction。当前用户指令、项目显式规则和已核实源码优先于历史记忆。检索失败时继续执行无长期记忆的任务。

## 6. 统一上下文组装

```text
System / Developer Instructions
Project Instructions（如 AGENTS.md）
Relevant Long-term Memories（有界、数据区）
Latest Compaction Summary（有界、数据区）
Recent Original Messages（保持工具协议完整）
Current User Task
Tool Definitions（由供应商协议独立传输）
```

这是逻辑组成，不要求将所有信息拼成一个字符串。当前用户任务已在近期消息中时不重复注入。先处理大型工具结果，再按预算压缩旧历史；必要时减少可选记忆。不能为了保留历史记忆而删除当前任务或破坏工具调用关系。

## 7. 部署与数据布局

```text
CodeHarness Python 服务进程
├── Web Backend / Agent Runtime
├── Session & Context Management
├── Mem0 OSS SDK（进程内）
├── 记忆处理任务（进程内）
├── SQLite
└── Qdrant Local
```

用户仍通过 CodeHarness 原有启动入口启动应用。无需 Docker、Node.js（为记忆功能）、独立向量数据库 Server 或记忆 HTTP 服务。前端沿用现有发布方式，不因此新增服务。若部署采用多个 Web worker，须验证本地向量库共享访问策略后再启用，不默认多进程共享同一路径。

建议运行数据目录（以现有应用数据目录为准）：

```text
~/.codeharness/
├── codeharness.db
├── memory/
│   ├── qdrant/
│   └── history.db
└── sessions/
    └── <session-id>/
        └── tool-results/
```

代码逻辑可沿用现有 session/context/provider 模块，仅新增必要的 compaction、offloading、memory adapter 及提取任务代码。不建议为每个函数建立一层 Service 或新增微服务。

## 8. 分阶段实施计划

| 阶段 | 内容 | 验收标准 |
|---|---|---|
| 0 | 盘点现有代码、锁定依赖、Mem0 Local PoC | Python 依赖可安装；已有 Provider 可适配；单进程重启后可召回；作用域隔离通过 |
| 1 | 短期记忆与压缩记录、上下文重建 | 原始历史不丢失；手动/自动压缩后能继续任务；工具调用边界合法 |
| 2 | 大型工具结果转存与溢出恢复 | 原始结果可分页读取；上下文超限有有限重试；不会产生无限压缩循环 |
| 3 | Mem0 长期记忆接入 | 用户/项目记忆增删改查、语义检索、跨会话注入通过 |
| 4 | 自动提取、去重与失败恢复 | 不阻塞主任务；重复处理受控；新旧事实更新与重启恢复通过 |
| 5 | 设置与可观测性、联合评测 | 模型配置复用；可禁用/删除记忆；Token、延迟、召回与任务成功率可统计 |

会话树、复杂记忆反思、知识图谱、独立向量服务以及多 Agent 共享记忆均不作为首期要求。

## 9. 测试与选型验收

### 9.1 短期记忆专项

使用相同 LLM、工具、任务、上下文窗口与输出预算，比较未压缩对照、简单滑窗与 Pi 风格压缩（可加入 Deep Agents 风格转存消融）。

- 连续多轮压缩后的任务完成率、约束保留率、关键文件与错误信息召回率。
- 压缩前后 Token、额外模型调用成本、压缩延迟、实际溢出次数。
- 工具调用合法性、超长输出恢复、摘要失败及重启恢复。

### 9.2 长期记忆专项

对照无长期记忆与简单关键词检索；可使用 LongMemEval/LoCoMo 公开评测与 CodeHarness 自建编程场景。固定模型、检索预算与评判标准，明确记录配置和版本。

- 项目知识、用户偏好、历史错误解决方案、中文和英文混合检索。
- 知识更新、重复记忆、无相关记忆时的拒绝召回、跨项目/用户隔离。
- Recall@k、答案正确率、任务成功率、P50/P95 延迟、额外 Token、磁盘与内存占用。
- 数据删除、Embedding 模型迁移、单进程重启、离线存储与故障降级。

硬性验收：无额外独立记忆服务、无 Docker；跨用户/项目越权检索测试必须全部通过；压缩不破坏原始历史及工具协议。其余性能阈值根据 PoC 基线制定，不虚构已达到的分数。

## 10. 开源来源与实施边界

- [Pi Agent 仓库](https://github.com/earendil-works/pi)：重点参考 compaction、session-manager、compaction utils 与 branch summarization。MIT。
- [Pi Compaction 文档](https://docs.pi.dev/latest/compaction)
- [Deep Agents 仓库](https://github.com/langchain-ai/deepagents)：重点参考 summarization、filesystem middleware 与 backends。MIT。
- [Mem0 OSS 仓库](https://github.com/mem0ai/mem0)：Python SDK、模型及向量存储配置。Apache-2.0。
- [Mem0 评测仓库](https://github.com/mem0ai/memory-benchmarks)
- [Qdrant Python Client](https://github.com/qdrant/qdrant-client)：本地持久化模式。
- [models.dev](https://models.dev/)

正式移植时固定上游 commit/tag，核查目标文件的实际许可与传递依赖，保留 MIT 版权和许可声明以及适用的 Apache-2.0 声明。源文件路径可能随上游版本变化。

本方案是此前公开资料调研的设计汇总，未重新抓取 Star 或 Benchmark，也未读取 CodeHarness 实际仓库、运行框架或完成 PoC。数据库字段、目录、接口、默认阈值与实施顺序均为设计建议，需要在阶段 0 对齐现有代码。若 Mem0 的 Provider 适配或本地存储不满足准入条件，应重新评估而不是强行引入额外服务。

**最终决策：短期记忆由 CodeHarness 自主管理，移植 Pi 的上下文压缩核心策略；工具结果转存参考 Deep Agents；长期记忆直接复用 Mem0 OSS Python SDK 与 Qdrant Local。保留统一 Provider 和现有 SQLite，满足单服务部署约束。**
