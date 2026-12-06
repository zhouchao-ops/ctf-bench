# 接口参考

[文档首页](README.md)

## 地址与认证

默认 REST 前缀为 `http://localhost:8765/api`，MCP 端点为 `http://localhost:8765/mcp`，传输使用 Streamable HTTP。

| 接口 | 令牌 |
| --- | --- |
| 管理 REST API | `KALI_ADMIN_TOKEN` |
| `/mcp`、`/api/evolution/agent/*`、`POST /api/events` | `KALI_MCP_TOKEN` 或管理令牌 |
| `/api/evolution/worker/*` | 仅 `KALI_WORKER_TOKEN` |
| `/health`、静态前端 | 无需令牌 |

认证头为 `Authorization: Bearer <令牌>`。未配置独立管理令牌时回退到 MCP 令牌。可用 `X-Task-Id` 指定任务归属。服务同时校验 Host 与浏览器 Origin。

项目未开放 Swagger、ReDoc 和 OpenAPI JSON 路由。完整请求模型见 [models.py](../server/models.py)、[evolution_models.py](../server/evolution_models.py) 、[experience_review_models.py](../server/experience_review_models.py) 和 [cves.py](../server/cves.py)。

## REST 调用示例

先将管理令牌导出为当前终端的 `KALI_ADMIN_TOKEN`：

```sh
curl --fail http://localhost:8765/api/status \
  -H "Authorization: Bearer ${KALI_ADMIN_TOKEN}"

curl --fail http://localhost:8765/api/tools/workspace_list/start \
  -H "Authorization: Bearer ${KALI_ADMIN_TOKEN}" \
  -H 'Content-Type: application/json' \
  -H 'X-Task-Id: api-example' \
  -d '{"arguments":{}}'
```

`/start` 返回 202 和 RunResult，包含 `id`、`status`、`stdout`、`stderr`、`exit_code`、`duration_ms` 等字段。保存 `id`，继续查询：

```sh
RUN_ID=替换为返回的id
curl --fail "http://localhost:8765/api/runs/${RUN_ID}" \
  -H "Authorization: Bearer ${KALI_ADMIN_TOKEN}"
curl --fail "http://localhost:8765/api/runs/${RUN_ID}/output?stream=stdout&offset=0&limit=16384" \
  -H "Authorization: Bearer ${KALI_ADMIN_TOKEN}"
```

运行详情返回完整记录，输出结果在 `result` 中。日志读取规则见[执行与输出](execution.md)。

## 管理接口

表中的 `{id}`、`{name}` 和 `{target}` 替换为对应实体标识。

| 方法与路径 | 用途 / 请求体 |
| --- | --- |
| `GET /api/status`、`GET /api/overview` | 服务状态、运行统计与概览 |
| `GET /api/tools` | 工具定义、版本、可用性和缺失依赖 |
| `POST /api/tools` | 创建，ToolSpec |
| `PUT /api/tools/{name}` | 修改，ToolSpec |
| `PATCH /api/tools/{name}` | 启停，`{"enabled":true}` |
| `DELETE /api/tools/{name}` | 删除工具并移除工具集成员关系 |
| `POST /api/tools/{name}/run`、`/start` | 同步或后台调用，`{"arguments":{...},"context":{...}}` |
| `GET /api/tools/{name}/versions` | 当前版本和历史快照 |
| `POST /api/tools/{name}/rollback` | `revision`、`expected_revision`、`note` |
| `GET /api/runs` | `limit` 1–100、`offset`、可选 `task` |
| `GET /api/runs/{id}` | 执行详情 |
| `GET /api/runs/{id}/output` | `stream`、`offset`、`limit` 4–65536 |
| `GET /api/runs/{id}/download` | 结束后下载日志，`stream` 为 stdout 或 stderr |
| `POST /api/runs/{id}/cancel` | 取消执行 |
| `GET /api/tasks`、`DELETE /api/tasks/{id}` | 列出任务目录、回收空闲目录 |
| `GET /api/toolsets`、`POST /api/toolsets` | 列出、创建工具集；Toolset |
| `PUT /api/toolsets/{id}`、`DELETE /api/toolsets/{id}` | 修改、删除工具集 |
| `PATCH /api/toolsets/{id}` | 批量启停，`{"enabled":true}` |
| `GET /api/knowledge`、`POST /api/knowledge` | 列出、创建知识源；KnowledgeSource |
| `GET /api/knowledge/adapters` | 已注册适配器名称 |
| `PUT /api/knowledge/{id}`、`DELETE /api/knowledge/{id}` | 修改、删除知识源 |
| `POST /api/knowledge/{id}/search` | `{"query":"关键词","limit":5}` |
| `GET /api/toolchains` | 环境和安装任务，可选查询参数 `q` |
| `POST /api/toolchains` | 申请依赖，`{"apt":["包名"]}` |

调用 `context` 可省略；提供时 `session_id` 必填，`task_id`、`agent_id` 默认 `main`，`tool_call_id` 可选。MCP 命令工具对应参数名为 `_context`。

CVE 记录的增删改查、批量导入及字段格式见[历史 CVE 库](cves.md#rest-与存储)。

分模块导出、导入预览及导入接口见[导入与导出](import-export.md#文件格式与-api)。

## 候选、发布与经验接口

| 方法与路径 | 用途 / 请求体 |
| --- | --- |
| `GET /api/evolution/proposals`、`POST /api/evolution/proposals` | 列出、提交候选；Proposal |
| `PUT /api/evolution/proposals/{id}` | 修改候选 |
| `POST /api/evolution/proposals/{id}/evaluate` | 请求评测 |
| `POST /api/evolution/proposals/{id}/publish`、`/reject` | 发布、拒绝；`{"note":"说明"}` |
| `GET /api/evolution/suites`、`PUT /api/evolution/suites/{target}` | 列出、保存评测集；Suite |
| `GET /api/evolution/releases` | 发布记录 |
| `POST /api/evolution/releases/{id}/rollback` | 回滚发布；`{"note":"说明"}` |
| `GET /api/evolution/context/{target}` | 正式定义与诊断上下文 |
| `GET /api/evolution/issues`、`POST /api/evolution/issues/{id}/retry` | 问题列表、重新分析 |
| `GET /api/evolution/artifacts` | 已发布 Skill/Agent 产物 |
| `GET /api/experiences`、`POST /api/experiences` | 列出、创建经验；Experience |
| `PUT /api/experiences/{id}`、`DELETE /api/experiences/{id}` | 修改、删除经验 |
| `GET /api/experiences/search?q=...` | 检索有效经验 |
| `POST /api/experiences/{id}/{status}` | 兼容管理员状态调整；状态规则见 `Experiences.decide` |
| `GET /api/experience-review/config`、`PUT /api/experience-review/config` | 读取、保存审核配置；ConfigUpdate |
| `POST /api/experience-review/test` | 测试当前填写的模型配置；ConfigUpdate |
| `POST /api/experience-review/{id}/retry` | 重新审核 |
| `GET /api/experience-review/{id}/history` | 审核历史，`limit` 1–100 |
| `POST /api/events`、`GET /api/events` | 提交事件、查看近期事件 |

Agent 路由使用 `/api/evolution/agent/` 前缀，提供候选提交和评测、上下文、问题领取和完成、产物读取、经验提交与检索；不提供评测集维护或发布权限。路由定义见 [evolution_routes.py](../server/evolution_routes.py)。

Worker 路由提供 `/claim`、`/{id}/complete`，以及 `/toolchains/claim`、`/toolchains/{id}`、`/toolchains/{id}/drain`，均位于 `/api/evolution/worker` 下。报告需要有效租约，由仓库 Worker 处理。

## MCP 工具

除启用的命令工具外，服务注册 13 个辅助工具：

| 工具 | 参数 | 返回用途 |
| --- | --- | --- |
| `toolbox_environment` | `query=""`、`limit=50` | 命令和软件包信息 |
| `toolbox_install_dependencies` | `apt` | 依赖任务状态 |
| `toolbox_run_status` | `run_id` | RunResult |
| `toolbox_run_output` | `run_id`、`stream="stdout"`、`offset=0`、`limit=16384` | 增量输出 |
| `toolbox_run_cancel` | `run_id` | 取消后的结果 |
| `toolbox_runs` | `task=null`、`limit=10` | 近期执行记录 |
| `evolution_context` | `target` | 工具定义、版本及失败信息 |
| `evolution_propose` | `kind`、`target`、`title`、`reason`、`content`、`evidence` | 候选 |
| `evolution_evaluate` | `proposal_id` | 排队或校验状态 |
| `cve_search` | `query=""`、`product=""`、`severity=null`、`limit=10`、`offset=0` | 本地 CVE 摘要、总数和分页信息 |
| `cve_get` | `cve_id` | 完整 CVE 记录 |
| `experience_search` | `query`、`limit=5` | 有效经验文档 |
| `experience_propose` | `title`、`problem`、`solution`、`evidence`、`tool=null` | 保存的经验 |

存在启用且可用的知识源时，另注册 `knowledge_search(source_id, query, limit=5)`。默认种子有 30 个命令工具，因此全新实例在未配置知识源时通常发布 43 个接口；实际以 `tools/list` 为准。

## Claude Code 任务

以下接口仅供管理员使用；创建任务需要启用 Claude Code 的镜像并配置 API Key 或网关 Token。

| 方法与路径 | 用途 |
| --- | --- |
| `GET /api/claude/status` | 功能可用性、默认模型、轮数及启动命令 |
| `GET /api/claude/tasks` | 任务列表，支持 `status`、`limit`、`offset` |
| `POST /api/claude/tasks` | 创建并排队：`prompt` 必填；`title`、`model`、`launch_command` 可选；默认 `mode: terminal`、`max_turns: 0` |
| `GET /api/claude/tasks/{id}` | Prompt、命令、状态、时间、结果与输出尾部 |
| `WS /api/claude/tasks/{id}/terminal/ws` | 原生终端输入、输出、尺寸同步和重连 |
| `GET /api/claude/tasks/{id}/terminal` | 兼容旧客户端的只读 SSE，`offset` 为输出字节偏移 |
| `POST /api/claude/tasks/{id}/cancel` | 取消排队或运行中的任务 |

启动命令和运行配置见[构建与启动镜像](container-builds.md#任务页面与启动命令)。

WebSocket 首帧发送 `{"token":"管理令牌","cols":120,"rows":32}`，认证前不返回任务内容。服务端以二进制帧发送原始 PTY 输出，以 JSON 帧发送 `state`、`ready`、`done` 状态。客户端使用 `{"type":"input","data":"消息\r"}` 输入，或以二进制帧传入原始字节（用于旧式鼠标协议）；每帧输入不超过 32 KB。使用 `{"type":"resize","cols":120,"rows":32}` 调整尺寸。断开连接不终止进程，重新连接从头重放日志。仅 `ready.interactive` 为 `true` 时接受输入。

交互任务的初始 Prompt 不超过 64 KB，轮数只能为 `0`（不限）。需要原先的一次性非交互调用时，API 可显式指定 `mode: batch`，并用 `max_turns` 设置轮数；该模式不提供终端输入。

## Claude Skills

以下接口需要管理令牌：

| 方法与路径 | 用途 |
| --- | --- |
| `GET /api/claude/skills` | 内置 Skills 列表、启用状态及元数据错误 |
| `GET /api/claude/skills/{id}` | 元数据及配套文件列表 |
| `GET /api/claude/skills/{id}/file?path=SKILL.md` | 文本文件内容，单文件不超过 1 MB |
| `PUT /api/claude/skills/{id}/enabled` | 启停，正文为 `{"enabled": true}` |

## 错误处理

REST 错误通常通过 `detail` 返回原因：

| HTTP 状态 | 常见原因 |
| --- | --- |
| 401 | 令牌缺失、错误或角色不匹配 |
| 403 | Host 或 Origin 不受信任 |
| 404 | 记录、版本或实体不存在 |
| 409 | 同名冲突、版本变化、活跃任务不可删除、日志尚不能下载 |
| 422 | Schema、参数或业务校验失败 |
| 429 | 执行队列已满 |
| 502 | 模型连接测试失败 |
| 503 | 服务关闭或工具链切换中 |
| 504 | 知识检索超时 |

命令执行失败通常保存在 RunResult 的 `status` 和 `stderr` 中，不等同于 HTTP 请求失败。MCP 命令结果通过 `structured_content` 返回，失败、超时和取消同时标记 `is_error`。
