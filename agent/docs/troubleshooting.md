# 故障排查

[文档首页](README.md)

先确认服务是否启动，再检查认证、工具参数和执行记录：

```sh
docker compose ps
docker compose logs --tail=100 toolbox
curl --fail http://localhost:8765/health
```

## 启动与连接

| 问题 | 检查与处理 |
| --- | --- |
| 提示先运行 `setup.sh` | 执行初始化脚本，确认 `.env` 有 `KALI_MCP_TOKEN`；已有文件不会自动补值 |
| 令牌长度或重复校验失败 | 三类令牌至少 24 字符，已设置值必须不同 |
| Docker 构建失败 | 根据日志区分镜像拉取、npm、uv 或 APT 阶段；检查对应网络源，APT 可配置 `KALI_MIRROR` |
| 8765 被占用 | 修改 `.env` 的 `PORT` 并重建容器；同步修改 `.mcp.json` 和其他客户端地址 |
| 面板登录返回 401 | 使用管理令牌；修改 `.env` 后用 `docker compose up -d` 更新容器环境 |
| 返回 Host/Origin 403 | 使用配置的本地地址；自定义域名需更新 `KALI_PUBLIC_URL` 及容器传值 |
| MCP 无法连接 | 检查 `/mcp` URL、HTTP 传输、Bearer 头和客户端环境变量；在本仓库可用 `scripts/claude.sh` 启动 |
| MCP 工具列表仍是旧内容 | 重新连接客户端；确认面板中工具已启用 |
| 本地后端首页打不开 | 先 `npm --prefix web run build`，或访问运行中的 Vite 开发页 5173 |

## 工具执行

| 问题 | 检查与处理 |
| --- | --- |
| 文件找不到 | 使用容器路径；宿主 `workspace/a` 对应 `/workspace/a`，同时检查 `workspace_mode` |
| 工作区无法写入 | Linux 宿主检查 UID 1000 对挂载目录的权限 |
| 命令或依赖不可用 | 在工具链页或 `toolbox_environment` 查询；宿主开发模式不具备完整 Kali 环境 |
| Python 库导入失败 | APT 安装的库使用 `/usr/bin/python3`；应用 `python3` 指向虚拟环境 |
| 参数返回 422 | 对照工具 Schema 检查名称、类型、必填项、枚举和路径格式 |
| 可选值导致悬空选项 | 将 `--option` 和值放入同一个条件参数组 |
| 任务一直排队 | 查看并发占用与资源锁；队列满时等待已有任务完成 |
| 返回 `running` 后没有最终结果 | 用返回的 ID 查询状态和分段输出，不要重复提交 |
| 页面没有即时输出 | 检查程序是否刷新 stdout；同时查看 stderr |
| 输出只有末尾 | 通过增量接口或下载日志读取；`output_truncated=true` 表示保存内容本身也有缺失 |
| 工具修改后仍使用旧定义 | 非默认任务已固定工具版本；以新任务 ID 验证新版本 |
| QEMU 提示加载器缺失 | 检查 `sysroot` 和 guest libc；完整动态程序使用 QEMU，局部指令模拟使用 Unicorn |
| 服务重启后调用中断 | 从执行记录读取已保存输出，再按需要重新提交任务 |

## Worker 与评测

| 问题 | 检查与处理 |
| --- | --- |
| 依赖或评测长期排队 | 启动宿主 Worker，查看 `data/worker.log` |
| Worker 401 | 检查独立 Worker 令牌；不带 `--project` 的模式需在终端导出该变量 |
| `waiting_dependencies` | 检查工具链安装任务及 `data/toolchain-logs/`，修正包名、版本或网络 |
| `waiting_idle` | 等待工具调用、评测和经验审核完成 |
| 切换时返回 503 | 等待镜像切换完成后重试 |
| 用例退出码为 0 仍不通过 | 对照 stdout 断言和耗时上限检查结果 |
| 线上可用但评测失败 | 默认评测容器无网络、无输入挂载，检查用例是否依赖外部条件 |
| 发布或回滚返回 409 | 刷新正式定义和评测集；版本变化后重新提交或评测 |

## 经验审核

| 问题 | 检查与处理 |
| --- | --- |
| 一直待审核 | 检查 `enabled`、模型名及 `require_api_key`；先测试连接 |
| `provider.auth` | 核对 API Key、模型权限和 API 地址 |
| `provider.rate_limit` | 降低审核并发，检查模型服务额度 |
| `response.format` | 确认供应商支持当前响应格式，可尝试 `response_format: none` |
| `budget.deferred` | 按模型能力调整上下文预算，或精简原始材料后重新审核 |
| 内容未通过 | 在详情查看具体评分和复核意见，补充证据或修改内容 |
| 检索不到 | 检查是否已验证、未过期，以及知识源是否启用、scope 是否匹配 |
| MCP 没有 `knowledge_search` | 在「设置 → 知识源」启用一个有适配器的来源；经验也可直接用 `experience_search` |

审核日志位于 `/data/experience-review.log`。更多字段说明见[经验库与 AI 审核](experience-review.md)。
