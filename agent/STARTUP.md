# 启明启动说明

本文件可单独保存。完整发布包包含工程、5 个 Skill、原工具导出和 Linux amd64 容器镜像；不包含对话、模型 Key、比赛 Token、VPN 证书或宿主机配置。

## 1. 准备环境

目标服务器需安装 Docker Engine、Docker Compose v2 和 Python 3.10 或以上版本，当前用户能运行 `docker`。完整镜像适用于 Linux amd64；ARM 服务器需使用后面的源码构建方式。建议至少 4 GB 内存、12 GB 可用磁盘。

## 2. 解压并启动

将发布包上传到目标服务器的任意工作目录，再执行：

```sh
tar -xzf qiming-linux-amd64.tar.gz
cd qiming
./start.sh --public-url 'http://你的服务器地址:8876'
```

将“你的服务器地址”替换为实际访问的域名或地址。启动入口会加载随包镜像、生成该实例独立的内部令牌、初始化持久化 Skill、调整应用数据目录权限，并启动服务。加载内置镜像无需联网下载工具。

如果只在服务器本地访问，可以直接运行 `./start.sh`，默认访问地址为 `http://localhost:8876`。默认使用 Docker 的全部网卡监听；如需限制网卡，加 `--bind '目标网卡地址'`。更换端口时同时填写访问地址和端口：

```sh
./start.sh --port 9000 --public-url 'http://你的服务器地址:9000'
```

这些设置保存到解压目录下自动生成的私有 `.env` 中。之后在该目录运行 `./start.sh` 即可沿用。部署目录可以迁移，不需要修改脚本中的路径。

## 3. 填写模型

浏览器进入启动入口输出的地址，在「设置 → 模型服务」选择 OpenAI 或 Anthropic 模式，填写 API 地址、Key 和模型名称，检查连接并保存。也可从 `deepseek-on` 的环境变量赋值格式导入配置；界面只读取赋值，不执行命令。

模型配置保存在 `data/model-service.json`，不写入镜像。初次启动没有保存的 Key 和历史对话，需要自行填写。经验提炼与检索功能保留；需要自动审核经验时，在「设置 → 经验审核」单独填写模型配置并启用，也可以人工审核。

## 4. 使用比赛 Skill

VPN 由目标服务器根据比赛平台提供的配置单独连接，发布包不携带任何现成 VPN 身份。对话中提供本次比赛 Token、比赛 API 地址、VPN 联通检查地址，并明确本次需要执行的操作。比赛 Skill 会从本轮指令或以下环境变量读取地址：

```dotenv
BENCHMARK_BASE_URL=
BENCHMARK_VPN_CHECK_URL=
```

如需长期保存地址，可在 `.env` 中填写后重启容器；Token 在实际任务中提供。VPN 检查地址必须由平台提供，包中没有预设的比赛网段或探测地址。普通启动不会自动开始比赛。

## 5. 日常操作

以下命令在解压后的 `qiming` 目录执行：

```sh
# 查看健康状态与日志
docker compose -f compose.qiming.yaml ps
docker compose -f compose.qiming.yaml logs --tail=80 toolbox

# 重启、停止
docker compose -f compose.qiming.yaml restart toolbox
docker compose -f compose.qiming.yaml stop toolbox

# 检查内置工具
docker compose -f compose.qiming.yaml exec toolbox python /app/scripts/check_tools.py
```

预期工具检查为 `30/30` 就绪。界面可直接进入，MCP 与 Worker 的内部令牌由每次全新部署随机生成，不使用固定值。

## 6. 数据迁移

运行数据保存在解压目录的 `data/` 和 `workspace/` 中；Skill 完整文件保存在 `data/skills/`，原工具导出在 `data/original-package/exports/`。容器内 `/app`、`/data`、`/workspace` 是固定的容器目录，与宿主解压位置无关。

迁移已有实例前先结束运行任务，再停止服务。将同版本工程连同 `data/`、`workspace/`、私有 `.env` 一起迁移到目标服务器。更新实际访问地址后执行 `./start.sh`。只复制镜像不会携带后续产生的数据。数据备份包含凭据和对话，应自行保管。

## 7. 从源码构建

源码包不含 `images/qiming-agent.tar`，启动时会联网构建并安装依赖；完整包也可主动重建：

```sh
./start.sh --build --public-url 'http://你的服务器地址:8876'
```

需要 Docker 镜像仓库、APT、npm 和 Python 软件源可达。镜像源可在 `.env` 配置 `NODE_IMAGE`、`UV_IMAGE`、`KALI_IMAGE`、`KALI_MIRROR`，模型 Key 不参与构建。更换 CPU 架构时使用此方式，数据目录仍可迁移。
