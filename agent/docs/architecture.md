# 项目架构

[文档首页](README.md)

## 运行组成

系统包含一个 ASGI 服务、一个浏览器面板，以及按需运行的宿主 Worker 和 Claude 改进进程。默认 Compose 只启动 ASGI 服务所在的 Kali 容器。

```mermaid
flowchart LR
    UI[Web 管理面板] -->|REST /api| API[FastAPI]
    Client[MCP 客户端] -->|HTTP /mcp| MCP[FastMCP]
    API --> Runner[Runner 执行器]
    MCP --> Runner
    Runner --> Cmd[Kali 命令和 Python 脚本]
    Runner --> Data[数据卷：SQLite、版本和日志]
    API --> Evolution[候选与评测队列]
    Host[宿主 Worker] -->|领取任务、报告结果| API
    Host --> Docker[评测容器 / 依赖镜像构建]
    Review[经验审核器] --> LLM[配置的模型 API]
    Review --> Data
```

模型生成候选和经验审核是两条独立流程：前者由宿主脚本调用 Claude Code，后者由服务按配置请求模型 API。普通 MCP 工具执行不要求配置审核模型。

## 目录与模块职责

| 路径 | 职责 |
| --- | --- |
| `server/app.py` | 组装服务、生命周期、管理 API 和静态前端 |
| `server/settings.py`、`security.py` | 环境配置、令牌角色、Host/Origin 校验 |
| `server/models.py`、`registry.py` | 工具模型、输入校验、argv、配置保存和版本快照 |
| `server/runner.py`、`output.py`、`tasks.py` | 并发、资源锁、进程组、输出采集、任务目录和版本固定 |
| `server/mcp.py` | 命令工具和辅助工具的 MCP 注册与调用转换 |
| `server/store.py` | SQLite 运行记录、实体、日志清理与恢复 |
| `server/evolution*.py` | 候选、评测标准、发布、回滚和队列接口 |
| `server/evaluation_worker.py` | 宿主领取评测并创建隔离容器 |
| `server/toolchains.py`、`toolchain_worker.py` | 依赖队列、镜像构建、空闲切换与失败回退 |
| `server/experience.py`、`experience_review*.py`、`review_budget.py` | 经验检索、版本、审核、合并与上下文预算 |
| `server/transfers.py` | 分模块导入导出、批量校验及重复记录处理 |
| `server/cves.py` | CVE 资料维护、批量导入与本地检索 |
| `server/knowledge.py`、`extensions.py` | 外部检索适配器协议与注册入口 |
| `tools/` | HTTP、数据库、二进制等命令包装脚本 |
| `web/src/pages/`、`components/` | 页面、编辑器、执行输出和通用 UI |
| `web/src/lib/api.ts`、`navigation.ts` | 前端类型、请求、令牌会话存储及导航 |
| `config/` | 种子工具、依赖清单和审核配置示例 |
| `scripts/` | 初始化、开发、Worker、Hooks 和产物同步 |
| `tests/`、`web/tests/` | 后端、容器回归入口与浏览器测试 |

## 一次工具调用

1. `AccessGuard` 检查 Host、Origin 和 Bearer 令牌，`TaskScope` 读取任务头。
2. API 或 MCP 将工具名、参数及可选上下文交给 `Runner`。
3. Runner 检查队列、工具启用状态、任务固定版本、依赖和参数；成功后创建运行记录。
4. 获取资源锁和并发名额，设置目录与精简环境，通过 argv 启动子进程组。
5. 持续保存输出，更新预览，完成或中断后记录状态并释放资源。
6. 执行失败进入事件/问题记录，供后续诊断和提出候选使用。

REST 和 MCP 共享同一 Runner，调用记录包含来源。MCP 的短等待仅改变返回时机，不改变硬超时和输出保存方式。

## 持久化

| 数据 | 保存位置 |
| --- | --- |
| 正式工具定义 | `<data_dir>/tools.yaml`，通过临时文件原子替换 |
| 工具版本 | `<data_dir>/versions/<name>/<revision>.json` |
| 执行记录、工具集、知识源、候选、发布、经验、CVE 等 | `<data_dir>/toolbox.db` |
| 每流执行输出 | `<data_dir>/run-output/` |
| 任务 HOME、临时目录、工作目录和固定定义 | `<data_dir>/tasks/` |
| AI 审核设置与分类日志 | `<data_dir>/experience-review.yaml`、`.log` |
| 共享输入与用户成果 | `workspace/`，Docker 下挂载到 `/workspace` |

SQLite 使用 WAL 和 NORMAL 同步。文件与数据库之间的发布过程采用可恢复状态；经验合并使用原子数据库写入。备份时应一致地保存整个数据目录，见[部署与维护](operations.md)。

## 并发和隔离边界

注册表、资源锁、后台任务和配置锁保存在进程内。当前部署要求单个 ASGI worker；不能直接通过 `uvicorn --workers N` 或多个容器共写同一数据目录来扩容。

任务目录用于避免状态冲突，独立评测容器用于限制候选执行环境。正式命令工具共享容器 UID、文件系统和外部网络，不具备逐工具或逐任务授权。配置工具、执行任意 Python 和读取运行记录都应限定在可信使用者范围内。

ToolSpec 快照固定参数、脚本和配置，但不固定镜像中的外部程序。需要可复现的交付时，应同时保存源码版本、配置、依赖锁文件及实际镜像 ID。

## 扩展方向

优先沿现有接口扩展：命令通过 ToolSpec，知识检索通过 KnowledgeAdapter，评测执行通过 DockerSandbox 与 `evaluate_job`。引入多实例、远程不可信用户或大规模任务调度前，需要先设计共享队列、配置通知、授权和任务存储，不能仅调整进程数量。
