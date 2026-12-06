# 配置参考

[文档首页](README.md)

## 配置从哪里读取

本地服务通过 [Settings](../server/settings.py) 读取 `KALI_` 环境变量和当前目录 `.env`，进程环境变量优先。Docker Compose 先用宿主机 `.env` 替换 [compose.yaml](../compose.yaml) 中的变量，再把 `environment` 中列出的值传入容器；宿主机 `.env` 不会整体注入容器。

因此，只在 `.env` 添加 `KALI_TASK_TTL` 等未列入 Compose 的变量，容器不会收到它。需要同时在 Compose 的 `environment` 中增加相应键，例如：

```yaml
services:
  toolbox:
    environment:
      KALI_TASK_TTL: ${KALI_TASK_TTL:-86400}
      KALI_OUTPUT_LIMIT: ${KALI_OUTPUT_LIMIT:-65536}
```

修改服务环境后用 `docker compose up -d` 重建服务容器，单纯 `restart` 不会更新容器环境。操作前等待任务完成。工具、知识源和网页 AI 审核配置另行持久化，保存后即时生效。

## 凭证

| 变量 | 用途 | 默认行为 |
| --- | --- | --- |
| `KALI_MCP_TOKEN` | MCP、Agent 候选接口、事件提交 | 必填，至少 24 字符 |
| `KALI_ADMIN_TOKEN` | 兼容需要鉴权的管理 API；也可访问 MCP | 为空时回退到 MCP 令牌 |
| `KALI_CONSOLE_NO_AUTH` | 工作台和管理 API 直接访问；MCP / Worker 继续鉴权 | `true` |
| `KALI_WORKER_TOKEN` | 领取和回报评测、工具链安装任务 | 为空时 Worker 接口不可用 |

已设置的令牌必须彼此不同。新安装由 `setup.sh` 自动生成；旧 `.env` 需手动补充。可用以下命令生成一枚令牌，再写入本地配置：

```sh
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
```

管理令牌不能替代 Worker 令牌访问 Worker 专用接口。认证按路由角色区分，没有用户账户、按工具授权或逐任务访问控制。Host 和浏览器 Origin 还须通过来源校验。

## 执行与存储

下表默认值来自 `Settings`。“Compose”表示当前文件已经传入该变量。

| 变量 | 默认值 | 范围或作用 | Compose |
| --- | --- | --- | --- |
| `KALI_CONCURRENCY` | `4` | 同时执行数，1–32 | 是 |
| `KALI_QUEUE_LIMIT` | `128` | 等待容量，0–4096 | 是 |
| `KALI_MCP_WAIT_SECONDS` | `3` | MCP 首次等待秒数，0–10 | 是 |
| `KALI_OUTPUT_LIMIT` | `65536` | 每流预览字节，1024–1048576 | 否 |
| `KALI_LOG_LIMIT` | `16777216` | 每次执行每流保存字节，1–256 MiB | 是 |
| `KALI_HISTORY_LIMIT` | `2000` | 保留执行记录数量，至少 100 | 否 |
| `KALI_TASK_TTL` | `86400` | 闲置任务目录保留秒数，至少 300 | 否 |
| `KALI_DATA_DIR` | `data` | 工具配置、SQLite、输出及任务目录 | 镜像设为 `/data` |
| `KALI_WORKSPACE_DIR` | `workspace` | 共享工作区 | 镜像设为 `/workspace` |
| `KALI_TOOLS_FILE` | `config/tools.yaml` | 首次启动种子；不覆盖已有配置 | 否 |
| `KALI_WEB_DIR` | `web/dist` | 前端构建目录 | 镜像设为 `/app/web/dist` |
| `KALI_PUBLIC_URL` | `http://localhost:8765` | 对外 MCP 地址、允许的 Host/Origin | 由 `PORT` 生成 |

预览截断与日志截断是不同状态，见[执行与输出](execution.md)。历史按完成次数批量清理，数量可短暂超过保留值；任务 TTL 不负责清理共享工作区。

## 评测与自动发布

| 变量 | 默认值 | 作用 | Compose |
| --- | --- | --- | --- |
| `KALI_AUTO_PUBLISH_TOOLS` | `[]` | JSON 数组，自动发布白名单 | 是 |
| `KALI_EVALUATION_ATTEMPTS` | `3` | 评测最大领取次数，1–5 | 否 |
| `KALI_EVALUATION_LEASE_SECONDS` | `900` | 评测租约秒数，900–3600 | 否 |

`.env` 中数组可写为 `KALI_AUTO_PUBLISH_TOOLS='["my_echo"]'`。满足白名单仍需通过代码中的全部发布条件，见[工具改进与评测](evolution.md)。

AI 审核配置保存在独立 YAML 文件中，不使用本表环境变量，见[审核配置](experience-review.md)。

## Compose 与镜像构建

| 变量 | 默认值 | 用途 |
| --- | --- | --- |
| `PORT` | `8765` | 宿主端口；容器仍监听 8765 |
| `TOOLBOX_IMAGE` | `kali-toolbox-toolbox:latest` | 构建及运行的镜像名；工具链 Worker 会更新此值 |
| `KALI_MIRROR` | `http://http.kali.org/kali` | Kali APT 源，仅构建时生效 |
| `EXTRA_PACKAGES` | 空 | 追加 APT 包，空格分隔 |
| `PWN_EXTRA` | 空 | 追加到容器系统 Python 的包，空格分隔 |

构建参数变化后执行 `docker compose up -d --build`。`config/runtime-packages.json` 也在构建时安装，适合记录持久依赖。

默认容器限制为 1 GiB 内存、256 个 PID、128 MiB `/tmp`，删除全部 Linux capabilities，并启用 `no-new-privileges`。工具任务的 `TMPDIR` 位于数据卷，不受 `/tmp` 的 128 MiB 限额约束。增加并发前同时考虑工具内存、子进程数和数据卷空间。

本地 `scripts/dev.sh` 的端口固定为 8765，不读取 `PORT`。需要更换开发端口时，手动启动 Uvicorn，并同步调整 Vite 代理和客户端 URL。
