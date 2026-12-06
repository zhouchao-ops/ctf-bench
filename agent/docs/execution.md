# 执行与输出

[文档首页](README.md)

## 从提交到完成

工具调用先创建记录，再排队执行。状态包括：

| 状态 | 含义 |
| --- | --- |
| `queued` | 已接受，等待资源锁或并发名额 |
| `running` | 子进程正在执行 |
| `success` | 子进程退出码为 0 |
| `failed` | 非零退出码或执行器错误 |
| `timeout` | 超过工具定义中的硬超时 |
| `cancelled` | 主动取消、服务关闭或重启恢复时中断 |

`duration_ms` 为执行耗时，`id` 为本次调用标识，供后续状态和日志查询使用。

## MCP 长任务

普通命令工具先等待 `KALI_MCP_WAIT_SECONDS`，默认 3 秒。已经完成则返回结果，否则返回 `id` 与 `queued` 或 `running`，服务继续后台执行。后续使用：

| MCP 工具 | 用法 |
| --- | --- |
| `toolbox_run_status(run_id)` | 状态、退出码和末尾输出预览 |
| `toolbox_run_output(run_id, stream, offset, limit)` | 分段读取日志，默认 stdout、偏移 0、16384 字节 |
| `toolbox_run_cancel(run_id)` | 取消排队或运行中的调用 |
| `toolbox_runs(task, limit)` | 找回近期运行 ID，默认 10 条，最多 50 条 |

读取输出时，下一次使用响应中的 `next_offset`：

```json
{"run_id":"替换为调用返回的 id","stream":"stdout","offset":0,"limit":16384}
```

响应包含 `text`、`next_offset`、`available_bytes`、`eof`。stdout 和 stderr 分别维护偏移；偏移按字节计算，接口处理 UTF-8 分段边界。`eof=false` 时可能暂时没有新内容，稍后继续读取；`eof=true` 表示执行已结束且保存部分已经读完。

拿到运行 ID 后，不要因首次响应仍是 `running` 而再次提交同一个任务。首次响应前失联可用 `toolbox_runs` 查找记录。服务没有跨请求提交幂等保证，重复提交会产生新的调用。

客户端断开后，已接受的 MCP 后台任务继续执行。

## 面板与 REST

面板约每 500 ms 查询一次预览，关闭执行抽屉不停止任务。到「执行记录」可以继续查看或取消。

| 接口 | 行为 |
| --- | --- |
| `POST /api/tools/{name}/start` | 返回 202 和 RunResult，适合后台任务 |
| `POST /api/tools/{name}/run` | 等待完成；请求取消可能中断调用 |
| `GET /api/runs/{id}` | 返回记录，当前输出在 `result` 中 |
| `GET /api/runs/{id}/output` | 增量读取，参数为 `stream`、`offset`、`limit` |
| `POST /api/runs/{id}/cancel` | 取消调用并保留已采集输出 |
| `GET /api/runs/{id}/download?stream=stdout` | 下载结束后的保存日志；运行中返回 409 |

REST 接口使用管理令牌，示例见[接口参考](api.md)。

## 输出保存和限额

stdout、stderr 持续保存到 `<data_dir>/run-output/<id>.stdout` 和 `.stderr`。数据库保存末尾预览，输出有变化时约每 250 ms 更新。

| 字段或配置 | 含义 |
| --- | --- |
| `KALI_OUTPUT_LIMIT` | 每流预览容量，默认 64 KiB |
| `truncated` | 预览只保留末尾，较早内容需通过增量接口读取 |
| `stdout_bytes`、`stderr_bytes` | 已采集字节数 |
| `stdout_offset`、`stderr_offset` | 当前预览的起始偏移 |
| `KALI_LOG_LIMIT` | 每次执行每流落盘上限，默认 16 MiB |
| `output_truncated` | 日志未完整保存，例如超过上限或采集异常 |

达到日志上限后仍排空管道，避免阻塞子进程，但超出的内容不再保存。日志是否完整由 `output_truncated` 标记。日志随运行历史清理，活跃任务不参与历史删除。旧记录没有日志文件时，只能读取当时已保存到数据库的输出。

## 超时、取消与重启

ToolSpec 的 `timeout` 控制硬超时。到时先向进程组发送 SIGTERM，最多等待约 500 ms 供程序刷新输出，再发送 SIGKILL 并排空输出管道。超时和主动取消都会保留已采集内容。

部分包装工具还有业务参数 `timeout`。例如 `bin_run` 内部超时返回退出码 124，此时外层可能记录为 `failed`；只有超过 Runner 的硬超时才是 `timeout`。判断原因需同时查看退出码和 stderr。

Python 子进程设置 `PYTHONUNBUFFERED=1`；环境存在 GNU `stdbuf` 时启用行缓冲。程序尚未写出或刷新到管道的内容无法采集。

正常关闭会取消后台任务并保存输出；异常重启把旧的 `queued`、`running` 记录改为 `cancelled`，从日志恢复预览，不自动重跑命令。日志没有对每块数据执行 fsync，主机断电时可能丢失尚未落盘的尾部内容。
