# 部署与维护

[文档首页](README.md)

## 数据位置

| 内容 | Docker 部署 | 本地开发 |
| --- | --- | --- |
| 正式工具、数据库、日志、任务和版本 | `toolbox-data` 命名卷，挂载 `/data` | `data/` |
| 共享输入和成果 | 宿主 `workspace/` → `/workspace` | `workspace/` |
| 令牌、端口、当前镜像 | 宿主 `.env` | `.env` |
| 持久依赖声明 | 宿主 `config/runtime-packages.json` | 同左 |
| Worker PID 和日志 | 宿主 `data/worker.pid`、`worker.log`、`toolchain-logs/` | 同左 |

Docker 业务数据位于命名卷，备份时从容器 `/data` 导出。`docker compose down` 保留命名卷；`docker compose down -v` 会删除它。

## 常用运维命令

```sh
docker compose ps
docker compose logs --tail=100 toolbox
docker compose logs -f toolbox
curl --fail http://localhost:8765/health
```

`/health` 只表明 HTTP 服务可响应。交付时还需登录面板、调用一个工具并检查结果；Worker、外部模型和具体工具依赖分别验证。

服务采用单实例、单 ASGI worker。不要通过多个 Uvicorn worker 共写同一数据目录，原因见[项目架构](architecture.md)。默认端口只绑定本机；若需要远程部署，应先补充接入认证、TLS、网络限制和访问控制设计。

## 升级

1. 在「执行记录」确认没有必须保留的排队或运行中任务，等待评测和依赖切换结束。
2. 停止宿主 Worker，避免它同时改写镜像及依赖清单；备份数据和配置。
3. 更新源码，核对锁文件、运行依赖以及配置变化。
4. 重建并启动服务：

```sh
docker compose up -d --build
docker compose ps
curl --fail http://localhost:8765/health
```

5. 登录面板运行 `workspace_list`，检查旧工具定义、经验和记录仍存在。
6. 更新宿主 Python 依赖后重启 Worker，重新连接 MCP 客户端。

新镜像不会自动覆盖运行中的 `tools.yaml`。升级工具定义需按下一节单独处理。服务重建会中断活跃调用，重启后不会自动续跑。

## 同步种子工具

最稳妥的日常修改方式是面板或管理 API。批量更新种子时，先导出运行配置：

```sh
docker compose cp toolbox:/data/tools.yaml ./tools.backup.yaml
```

该备份可能包含脚本和私有配置，另行保存，不要提交仓库。

只增加种子中缺少的工具：

```sh
docker compose exec toolbox python /app/scripts/merge_tools.py \
  /app/config/tools.yaml /data/tools.yaml
docker compose restart toolbox
```

以种子完整替换运行定义：

```sh
docker compose exec toolbox python /app/scripts/merge_tools.py \
  /app/config/tools.yaml /data/tools.yaml --sync
docker compose restart toolbox
```

`--sync` 会覆盖同名工具并删除种子中不存在的自定义工具。执行前停止编辑和新任务提交，备份并比较差异；脚本没有预览模式。不加 `--sync` 保留同名定义，但重新序列化旧定义时可能补入默认字段，尤其要检查 `workspace_mode`，见[审查记录](review.md)。

容器种子来自镜像，修改仓库 `config/tools.yaml` 后须先重建镜像。直接改数据文件不会通知内存注册表，因此合并后需重启。本地开发对应命令：

```sh
.venv/bin/python scripts/merge_tools.py config/tools.yaml data/tools.yaml
```

## 一致性备份

先暂停宿主 Worker 和写入操作，等待任务完成。下面采用停机复制，避免只复制 SQLite 主文件而遗漏 WAL 中的数据：

```sh
umask 077
BACKUP_DIR="$HOME/kali-toolbox-backups/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$BACKUP_DIR/data" "$BACKUP_DIR/workspace" "$BACKUP_DIR/config"
docker compose stop toolbox
docker compose cp toolbox:/data/. "$BACKUP_DIR/data/"
cp -a workspace/. "$BACKUP_DIR/workspace/"
cp .env "$BACKUP_DIR/.env"
cp config/runtime-packages.json "$BACKUP_DIR/config/runtime-packages.json"
docker compose start toolbox
```

确认所有复制命令成功，再恢复 Worker。备份应同时附上源码提交标识及当前镜像标识；如项目尚有未提交代码，还需保存相应源文件。查看运行镜像 ID：

```sh
docker inspect --format '{{.Image}}' "$(docker compose ps -q toolbox)"
```

需要离线重现时，用 `docker image save` 保存实际镜像，再通过 `docker image load` 导入。Kali rolling 和未固定版本的 APT 包会变化，仅保存锁文件不足以复现整个系统环境。

## 恢复到独立实例

恢复应使用新数据卷，避免将新旧数据库、日志和版本混在一起。以下步骤在恢复用源码目录中执行；将 `BACKUP_DIR` 改为已有备份的绝对路径，并保证原服务端口已释放：

```sh
BACKUP_DIR=/absolute/path/to/backup
cp "$BACKUP_DIR/.env" .env
cp "$BACKUP_DIR/config/runtime-packages.json" config/runtime-packages.json
mkdir -p workspace
cp -a "$BACKUP_DIR/workspace/." workspace/
docker compose -p kali-toolbox-restore run --rm --no-deps \
  --user 0 --entrypoint sh \
  -v "$BACKUP_DIR:/backup:ro" toolbox \
  -c 'cp -a /backup/data/. /data/ && chown -R 1000:1000 /data'
docker compose -p kali-toolbox-restore up -d
```

前提是 `.env` 指定的镜像已经通过导入或构建准备好，`kali-toolbox-restore` 对应的数据卷尚未使用，恢复目录中的 `workspace/` 也没有待保留内容。后续命令沿用同一 `-p` 项目名。Linux 宿主还需确认 UID 1000 对共享工作区有适当写权限。

恢复后检查健康接口、管理登录、工具、执行记录、经验及版本历史，再运行一次工具。运行中状态会按重启恢复逻辑标为中断。凭证备份包含敏感信息，应限制读取权限；如在另一环境交付，可重新生成令牌并更新客户端和 Worker。

## 交付验收

| 项目 | 操作 | 通过条件 |
| --- | --- | --- |
| 服务 | Compose 启动，访问 `/health` | 返回 `status: ok` |
| 管理认证 | 管理令牌登录 | 能查看概览；错误令牌被拒绝 |
| 基础执行 | 运行 `workspace_list` | 成功并生成记录 |
| MCP | 客户端连接并调用同一工具 | 工具可发现，返回结构化结果 |
| 日志 | 运行输出较多的本地测试工具 | 能查看预览、读取分段、结束后下载 |
| 任务与版本 | 两个不同任务 ID 调用工具 | 记录归属分开，任务目录可查 |
| 工具管理 | 创建、运行、停用、删除一个测试工具 | 操作与 MCP 可见性一致 |
| 持久化 | 重启后查看工具和记录 | 数据保留，中断任务状态明确 |
| 评测与回滚（按需） | 启动 Worker，评测简单候选，再发布和回滚 | 保存报告及发布历史 |
| 经验审核（按需） | 测试模型连接，提交有证据的经验 | 能看到审核过程，检索仅返回有效经验 |
| 工具链（按需） | 查询环境，安装预定扩展依赖 | 任务就绪且命令可查询；事先安排维护窗口 |
| 恢复 | 在独立数据卷恢复备份 | 工具、经验、记录及调用可用 |

交付时记录代码版本、镜像 ID、服务端口、Worker 启动方式、配置负责人及各项验收结果。
