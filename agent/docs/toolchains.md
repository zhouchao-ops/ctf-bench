# 工具链与 Worker

[文档首页](README.md)

工具定义声明“需要什么包”，宿主 Worker 负责构建镜像和切换服务。MCP 容器不挂载 Docker socket，也不在运行期间通过 root 安装软件。

## 启明完整工作台

使用 `./scripts/start-container.sh` 会在启动阶段自动构建并安装内置工具与 `config/runtime-packages.json` 的依赖；无需宿主 Worker。普通重启复用镜像，追加依赖后重新执行启动脚本。详见[启动说明](ai-startup.md)。以下 Worker 流程用于原 `compose.yaml` 部署，不会由完整工作台默认启动。

## 查询和声明依赖

在「设置 → 工具链」查看已安装命令、包和安装任务。MCP 可用 `toolbox_environment(query, limit)` 查询，再用 `toolbox_install_dependencies(apt)` 提交包名列表。

工具定义也可声明：

```yaml
name: redis_version
title: Redis 客户端版本
description: 查询已安装 Redis 客户端的版本。
command: redis-cli
args: [--version]
dependencies:
  apt: [redis-tools]
```

包字段接受仓库包名或 `包名=版本`，不接受 URL、安装脚本或命令行选项。工具缺少依赖时不能执行；候选评测缺少依赖时进入 `waiting_dependencies`，就绪后重新排队。安装完成不会直接发布候选。

## 启动宿主 Worker

需要项目 Python 依赖、可用的 Docker、运行中的 Compose 服务，以及已同步到容器的独立 `KALI_WORKER_TOKEN`。

```sh
uv sync --locked --group dev
.venv/bin/python scripts/start_worker.py
```

启动器从项目 `.env` 读取配置，创建后台 Worker，记录 PID 至 `data/worker.pid`。日志位于宿主 `data/worker.log`，构建日志位于 `data/toolchain-logs/`。这些文件不在容器命名卷中。

同一项目只运行一个 Worker。后台进程不会在宿主重启后自动启动，需要重新执行启动器或纳入宿主服务管理。停止时读取 PID 文件，核对它仍对应 `server.evaluation_worker`，再发送 SIGTERM；PID 文件本身不能证明进程身份。

调试时也可在前台运行：

```sh
.venv/bin/python -m server.evaluation_worker \
  --project "$PWD" --url http://127.0.0.1:8765
```

此模式同时处理依赖和评测。只评测、不管理线上镜像的模式见[工具改进与评测](evolution.md#仅运行评测-worker)。

## 安装状态与镜像切换

| 状态 | 含义 |
| --- | --- |
| `queued` | 等待宿主 Worker |
| `building` | 基于当前运行镜像构建派生镜像 |
| `waiting_idle` | 等待工具调用、评测和经验审核空闲 |
| `applying` | 暂停接收新执行并切换镜像 |
| `ready` | 已确认依赖就绪 |
| `failed` | 安装失败，查看详情及构建日志 |

构建期间现有工具可继续执行。进入切换阶段后，新任务可能收到 503，应稍后重试。切换失败会尝试回退原镜像及依赖清单；失联任务使用租约恢复，最多尝试三次。包名、版本或网络错误修正后可以重新提交。

安装完成后，Worker 把依赖写入 `config/runtime-packages.json`，把当前镜像写入 `.env` 的 `TOOLBOX_IMAGE`。后续从仓库构建时也会安装清单中的包。Worker 构建和切换期间，不要同时手工部署或修改这两个文件。

没有 Worker 时请求会保留在队列中。对于需要安装包的调用，仅重启 MCP 容器不会推动队列。

## 手工追加依赖

长期固定的包也可通过 `config/runtime-packages.json` 管理，或在 `.env` 配置：

```dotenv
EXTRA_PACKAGES=seclists
PWN_EXTRA=angr
```

随后按[升级步骤](operations.md)重建镜像。`PWN_EXTRA` 安装到系统 Python，工具需用 `/usr/bin/python3` 调用。增加大型库前检查构建空间和运行内存。

## 数据库客户端示例

[config/db_client.yaml](../config/db_client.yaml) 描述 `db_client`，调用 `mariadb`/`mysql` 与 `redis-cli`。它尚未注册到默认种子，可用管理 API 创建：

```sh
.venv/bin/python - <<'PYCODE'
import os
from pathlib import Path
import httpx
import yaml
from dotenv import dotenv_values

config = {**dotenv_values('.env'), **os.environ}
token = config.get('KALI_ADMIN_TOKEN') or config['KALI_MCP_TOKEN']
url = f"http://localhost:{config.get('PORT', '8765')}"
spec = yaml.safe_load(Path('config/db_client.yaml').read_text())
response = httpx.post(url + '/api/tools', json=spec,
                      headers={'Authorization': f'Bearer {token}'})
response.raise_for_status()
print('已创建 db_client')
PYCODE
```

需要先按开发指南安装 Python 依赖。已有同名工具会返回 409，此时在面板检查和编辑现有定义，不要重复创建。

该工具用 `json_stdin` 传递完整参数；SQL 经标准输入发送，Redis 多条命令在同一连接执行，并支持引号内的分号。只有 `command` 参数必填，其余参数可省略，完整 Schema 见配置文件。密码不放在 argv 中，但仍可能保存在执行参数记录中。

数据库回归入口为 `tests/native/Dockerfile`，运行步骤见[开发指南](development.md#容器内回归)。
