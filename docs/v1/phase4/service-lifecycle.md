# 服务生命周期与所有权

## 启动与关闭
1. 解析可信全局配置、CLI 参数，校验数据目录权限、本地文件系统和监听地址；获取数据目录 OS 排他锁（进程退出自动释放，禁止依据 PID 文件存在性强行接管）。
2. 检查 Alembic revision，备份后按明确授权迁移；初始化 app.db、checkpoint saver、可选 memory。锁覆盖迁移和执行全过程。
3. 核对历史 runs、checkpoint、工具日志、interaction、能力快照；无法确定外部效果时标记 RECOVERY_REQUIRED 并停止相关 run。加载未开始的 CREATED 队列。
4. 创建 supervisor、scheduler、共享资源及限额，ready 后才接受新任务。FastAPI lifespan 负责资源创建和释放；服务启动失败应释放已获得的资源。
5. 收到 SIGINT/SIGTERM：拒绝新 start/resume（503），允许有限时间读取和取消，停止领取队列，通知 SSE 关闭（不伪造终态）。已等待用户的 run 保留；尚未开始的 CREATED 保留；运行中的任务请求协作取消，先等待工具退出与日志提交，再关闭 MCP、Mem0、checkpoint、DB、最后释放锁。超时不能假报 CANCELLED；下一启动对账。Uvicorn graceful timeout 应大于应用 drain 预算并实测 lifespan 顺序。

## 所有权边界
| 对象 | 所有者 |
|---|---|
| 数据目录 | 单宿主进程 OS 锁 |
| Run | supervisor + lease owner/epoch |
| 工作区 | 规范化路径冲突锁，默认服务内全局单槽 |
| Memory | 单宿主持有 Milvus Lite，遵从 V0.2 生命周期 |
| HTTP/SSE | 单连接，无运行所有权 |

在 V0.1 已有锁基础上实现，不使用仅 asyncio.Lock 的跨进程假保障。数据目录锁文件用同一 inode、禁止运行时删除；路径 canonicalize；验证软链接/相对路径指向同一目录不能重复获得锁。不同数据目录也应通过用户私有全局工作区锁或等效机制拒绝相同/嵌套工作区的并行执行；若无法保证，明确限制只允许一个宿主执行并在 P4-02 验证。外部编辑器不受这些锁约束，仍用预期哈希检测文件变化。禁止在 NFS 等未经验证的锁语义环境运行。

## 健康检查
`GET /health/live`：进程活着，最小无敏感信息响应。`GET /health/ready`：启动核对、调度器、关键数据库是否就绪，未就绪 503；不因模型额度耗尽或可选 memory 不可用把服务伪装为完全宕机，授权状态接口可展示降级。不得在每个 health 请求触发 LLM、MCP 或向量库写入。健康检查不泄露路径、账号、版本细节。

## 崩溃场景
| 故障点 | 处理 |
|---|---|
| CREATED 已提交，notify 丢失 | 周期扫描发现，领取前 CAS |
| RUNNING 未发起工具 | 核对 checkpoint；仅可证明安全的恢复，否则 FAILED + RECOVERY_REQUIRED |
| 工具 RUNNING 后崩溃 | UNKNOWN；检查外部效果，不自动重发 Shell/MCP |
| 等待 checkpoint 已写但投影未完成 | 根据稳定 ID 补齐 interaction 和状态 |
| 回答已存但 resume 未消费 | 核对 checkpoint 与 answer ID；可证明未消费才恢复 |
| 旧进程或子进程仍可能运行 | 禁止接管相应工作区；人工核对，租约不等于外部 fencing |
| 终态事务已提交、通知丢失 | 从持久化事件重放 |

已挂起的取消任务不得复用其挂起 checkpoint；沿用 V0.1 清理/重建规则。V0.4 不承诺任意点无损恢复、跨进程 exactly-once 或自动恢复未知副作用。
