# Workflow DSL 与版本治理
YAML 供人工编辑，JSON 为内部唯一规范化结构，JSON Schema Draft 2020-12 + Pydantic + 语义校验。YAML safe loader 仍需限制字节数、深度、节点数，拒绝重复 key、alias/anchor、tag、非 JSON 类型、NaN；不支持 include、远程引用或模板执行。导入不执行、不自动授权；所有字段严格校验。见 [schema](workflow.schema.json) 与 [示例](examples/development.yaml)。

根字段 schema_version=1、name、inputs（字段名→类型）、roles（alias→已存在 AgentDefinition revision ID）、limits、body。节点拥有全定义唯一 id。节点 kind：sequence（steps 顺序执行）；parallel（branches 均为 block，全部成功才通过，失败等待活动分支安全收敛）；if（condition,then,else）；loop（body,until,max_iterations，先执行一次再判定）；agent（role, instruction, bindings, output）；task_group（goal,bindings,role,output）；ask_user（question,answer_type,options,output）；approval（question,output）。叶节点输出是一个命名对象；块不隐式合并变量。每个叶节点输出字段类型必须声明并经后端校验。示例只使用标量字段，复杂产物以授权 Artifact ID 传递。

## 变量和类型
根 inputs 类型为 string/integer/number/boolean 或 string_list。引用固定结构 `{"ref":"inputs.goal"}` 或 `{"ref":"nodes.review.passed"}`；禁止任意对象路径、数组索引、秘密引用和表达式插值。bindings 为局部参数名→引用，指令正文作为普通文本，绑定值以独立结构化上下文附加，不能生成系统级指令。输入、输出大小有限。条件只允许 bool eq/ne、数值 lt/lte/gt/gte、字符串/标量 eq/ne、all/any/not；精确类型检查（bool 不视作 int），缺失值报错而非 false。输出不符合 schema 时节点失败，不执行后继。

静态数据流分析：sequence 仅能读取已成功的前置节点；parallel 分支之间不可读取彼此结果，join 后可读取所有分支确定输出；if 后只暴露两侧共同可保证的已有值（不同分支 id 不同，因此默认不暴露分支内部输出）；loop 内每轮只读进入循环前的值与本轮前置节点，until 只读本轮保证产生的值；循环外可读取最后成功轮保证输出。禁止自引用、未来引用、跨分支引用和上轮隐式读取。需求澄清多轮历史由专用会话续接策略（见 execution）保存；不通过跨轮任意变量共享实现。

## 草稿和发布
Draft 可编辑，带 revision counter/ETag，If-Match 防止多窗口覆盖；发布时校验并冻结 canonical JSON + SHA256 + schema version + role revision refs。序列化规范：UTF-8，key 排序、无多余空白、禁止 NaN，字符串不做隐式归一化；同一服务实现计算 hash，客户端不作为权威。layout 独立记录，不参与执行 hash；移动节点不改变语义。已发布 revision 不可修改，编辑创建新 draft。每个 WorkflowRun 固定 revision、解析的角色/权限/能力快照、输入、预算、workspace、目标基线 SHA。恢复不偷偷升级定义；旧 schema adapter 不兼容时显式阻断。删除只归档，不删除运行证据。导出不含 API Key、授权 token、运行数据或宿主绝对路径；角色引用在另一实例需重新绑定。模板只是一份可复制的定义，不是权限授权。发布不等于批准执行。

## 校验层
1. JSON Schema 检查字段与节点形状；2. 全局 id 唯一、role 存在、字段类型和数据流、空分支拒绝；3. 节点/深度/并发/循环展开上限，最坏执行数乘积检查；4. workspace grant、角色 scope、能力支持和预算；5. 发布及每次实际执行/恢复再核对。UI 校验只改善体验，后端权威。定义升级需明确迁移，禁止静默丢弃未知字段。

## 固定输出与结果绑定补充
ask_user 的 question_ref 可引用前置 string 输出，作为不可信纯文本展示；固定 question 是无引用时的文本。单选/文本输出必须为 `{answer: string}`，多选为 `{answer: string_list}`，单/多选 options 必填且值唯一；文本禁止 options。approval 固定 `{approved: boolean}`。task_group 的成功输出固定 `{accepted_sha: string, report_id: string}`，由服务从真实验收记录生成而非模型声明；role 指定 Planner，其他角色绑定按已冻结 V0.6 group profile 解析、确认，不使用隐式最新版本。agent output 由 ModelProvider 支持的结构化输出或经过校验的最终 JSON 产生，失败不得假装成功。continuity 只允许 loop 中 agent 节点开启，且不能跨并发分支复用 session。示例 revision ID 为占位，导入后需绑定实际角色。

其他可导入模板：[并行分析](examples/parallel-analysis.yaml)、[需求澄清](examples/clarification.yaml)。这些示例只验证结构，尚未绑定真实角色或运行。全局 max_iterations 配置默认 5；硬上限 10 仅在用户明确调整受信任全局设置后可用。运行时 total deadline 与预算在启动请求/现有 budget policy 中确认，不属于 YAML 自授权字段。
