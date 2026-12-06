# 容器构建与工具安装

[文档首页](README.md)

## 完整工作台

```sh
./scripts/start-container.sh
```

此命令通过 `compose.qiming.yaml` 顺序构建 MCP 工具镜像和智能体镜像，安装工具依赖、校验内置工具，再启动启明。界面、MCP、智能体共用同一个工具环境，模型 Key 在启动后的设置页填写。数据保存在项目 `data/` 与 `workspace/`，目录应允许 UID 1000 写入。

启动时先初始化 `data/skills/` 与 `data/original-package/exports/`，分别挂载原 Skill 文件和工具导出数据，已有内容不被覆盖。直接使用 Compose 前先运行 `python3 scripts/prepare_data.py`；缺少挂载源时 Compose 会报错，避免把空目录当成已有数据。备份和迁移见[数据迁移](data-migration.md)。

只准备镜像，不切换运行服务：

```sh
./scripts/start-container.sh --build-only
```

首次构建安装 Dockerfile 中的系统、网络、Web、口令与二进制分析工具，以及 `config/runtime-packages.json` 中的额外依赖。构建结束和每次容器启动都会检查内置工具的命令、包装脚本、系统 Python 模块、已声明软件包和默认字典。检查失败返回非零退出码，不能把缺少依赖的镜像当作构建成功。检查不执行扫描、不连接比赛、不发送模型请求。

依赖保存在镜像层，重启无需重新下载。修改依赖清单后再次运行启动脚本，构建缓存只会重建受影响的层。安装在镜像构建阶段以 root 完成；运行阶段仍是普通用户、只读根文件系统，且不挂载 Docker socket。

## 网络和追加依赖

在私有 `.env` 中按需填写：

```dotenv
QIMING_BIND=127.0.0.1
QIMING_PORT=8876
KALI_PUBLIC_URL=http://localhost:8876
KALI_MIRROR=http://mirrors.ustc.edu.cn/kali
QIMING_MEMORY=4g
```

`NODE_IMAGE`、`UV_IMAGE`、`KALI_IMAGE` 可指定可达的镜像源；默认使用原上游镜像。也可以先将镜像拉取到本机，再使用本地标签。不要把模型密钥写入构建参数。

长期依赖写入 `config/runtime-packages.json` 的 `apt` 数组。也支持 `EXTRA_PACKAGES` 追加 APT 包和 `PWN_EXTRA` 追加系统 Python 库。包名可固定版本，不能填写 URL 或命令。`CLAUDE_CODE_VERSION` 可固定运行时版本，默认保持原项目的 2.1.285；这与网页中选择的模型名称不同。

## 单独构建

```sh
./scripts/build-mcp.sh
./scripts/build-claude.sh
```

原有 `compose.yaml` 和 `compose.claude.yaml` 保留供原部署使用。新的完整工作台使用独立的 `compose.qiming.yaml`，不要将两套 Compose 同时启动在同一端口。

在线追加包仍可使用[原宿主 Worker 流程](toolchains.md)，其安装和切换配置需要匹配所用 Compose 部署。完整工作台的默认安装入口是启动脚本，不会仅因提交了一个安装请求就假定 Worker 在线。

ai 上的具体启动和验证见[ai 启动说明](ai-startup.md)。
