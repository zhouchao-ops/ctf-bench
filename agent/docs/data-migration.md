# 原始数据与容器迁移

核对对象是开始设计前端前收到的 `penmcp-main.zip`（2026-10-13，857,997 字节），SHA-256 为 `193a0037cce902397192959533f5c4f7a3ebbb64c585af1e17376de28329947e`。原始 7 个文件的校验值记录在 `exports/source-manifest.json` 的 `original_files` 中；`files` 记录当前可迁移版本的校验值。发布版本将固定目标地址改为本轮参数或环境变量，保留原工作流程与经验沉淀逻辑。

| 原始内容 | 数量 | 持久化位置 | 容器内位置 |
| --- | --- | --- | --- |
| Skill 完整文件 | 5 | `data/skills/` | `/app/integrations/claude/skills/`（只读） |
| 工具定义导出 | 31 条 | `data/original-package/exports/tools.json` | `/app/exports/tools.json`（只读） |
| 工具集导出 | 1 条 | `data/original-package/exports/toolsets.json` | `/app/exports/toolsets.json`（只读） |

5 个 Skill 是 `binary-exploit`、`kali-toolbox-ops`、`toolbox-evolve`、`tsec-benchmark`、`web-exploit`。保留原内容与加载流程，启用状态继续存放在 `data/toolbox.db`。完整 Skill 文件与启用软链接一起迁移；容器内固定路径不随宿主工程位置变化。

原压缩包没有经验积累导出、任务数据库、CVE 数据或实际工作文件（`workspace/` 只有空占位文件）。文档曾提及 CVE 导出，但实际文件缺失。工具导出仅作为原始配置快照保留，需要时使用现有导入功能，不自动替换运行中的工具配置。

`scripts/prepare_data.py` 在启动时复制缺失的 Skill 目录和原始导出目录；已存在的目录完全保留。修改持久化 Skill 后，重建镜像或重新启动不会覆盖修改。服务继续将新增经验、历史任务、工具版本、模型设置、会话与日志写入 `data/`，工作文件写入 `workspace/`。

## 完整迁移

先结束正在执行的任务。源服务器在工程根目录执行：

```sh
mkdir -p deployment
chmod 700 deployment
umask 077
docker compose -f compose.qiming.yaml stop toolbox
tar -czf deployment/qiming-data.tgz data workspace .env
docker compose -f compose.qiming.yaml start toolbox
docker image save qiming-agent:local | gzip > deployment/qiming-image.tar.gz
```

停服期间打包可保证 SQLite、会话和工作文件一致。备份包含模型 Key、服务令牌和历史内容，仅传给目标服务器，不提交 Git。以上固定文件名会替换同名旧备份，需保留多份时请添加日期后缀。不要在源服务器和目标服务器同时运行同一任务。

把**同一版本完整工程**、`qiming-data.tgz`、`qiming-image.tar.gz` 复制到目标服务器。安装 Docker Compose 后，在目标工程根目录执行（恢复到全新空目录，不与另一实例数据混合）：

```sh
docker image load -i qiming-image.tar.gz
tar -xzf qiming-data.tgz
sudo chown -R 1000:1000 data workspace
chmod 600 .env
```

编辑 `.env`，将 `QIMING_BIND` 改成目标服务器网卡地址或 `127.0.0.1`，将 `KALI_PUBLIC_URL` 改为新的访问地址。随后执行：

```sh
python3 scripts/prepare_data.py
docker compose -f compose.qiming.yaml up -d --no-build --wait toolbox
docker compose -f compose.qiming.yaml exec toolbox python /app/scripts/check_tools.py
```

恢复后检查 Skill 列表、历史任务和模型设置。迁移镜像自带工具，无需联网安装；源与目标须使用兼容 CPU 架构，当前 ai 镜像为 Linux amd64。跨架构时应在目标服务器重新构建镜像，仍可使用同一份数据。

仅迁移 Git 工程或镜像不会携带运行数据；首次全新启动会从工程初始化原有 Skill 和工具导出，不会自动恢复任何历史记录或密钥。
