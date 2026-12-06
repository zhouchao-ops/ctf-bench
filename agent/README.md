# 启明

面向复杂网络环境的自主漏洞挖掘与风险验证智能体

发布包的独立启动与迁移步骤见[启动说明](STARTUP.md)。

原压缩包中的 Skill、工具导出及后续运行数据的挂载和迁移见[数据迁移](docs/data-migration.md)。

统一调度工作台、独立 CLI 和七状态数字人共享实际任务记录。比赛及其他工作流程通过对话调用原有 Skill。

## 功能

- 对话创建任务、追加指令、停止执行和查看历史记录。
- 数字人跟随实际工具与任务事件变化，支持全屏与悬浮显示。
- MCP 工具管理、执行记录、Skill 管理、经验库、CVE 库和知识检索。
- 原有工具队列、工作目录隔离、工具版本、评测及 Worker 流程。

项目基于原 Kali Toolbox 工程，工程内部保留原有技术标识和兼容入口。工作台默认按内网要求无需登录；MCP 与 Worker 继续使用独立令牌。

## 启动

需要 Docker Compose 和 Python 3。在项目根目录执行：

```sh
./start.sh --public-url 'http://你的服务器地址:8876'
```

打开 `http://localhost:8876/#agent`，在设置中填写模型地址、API Key 和模型名称。启动入口自动构建完整工具与智能体镜像，安装内置及追加依赖，并检查工具是否就绪。普通重启复用镜像中的依赖；追加工具包后重新执行启动入口。详见[工作台说明](docs/workbench.md)和[镜像构建](docs/container-builds.md)。

命令行连接同一工作台：

```sh
python3 scripts/qiming.py --url http://localhost:8876
```

比赛接入在对话中调用原有 `tsec-benchmark` Skill，明确要求检查连接或执行任务。系统没有额外的比赛连接表单和比赛专用调度器。

## 开发

```sh
uv sync --group dev
uv run pytest
cd web
npm ci
npm run build
```

完整网页回归步骤见[工作台说明](docs/workbench.md#开发验证)。自动化界面测试使用隔离数据和固定测试运行器，不调用实际模型或比赛。

## 目录

| 目录 | 内容 |
| --- | --- |
| `web/` | React 工作台、交互终端和数字人 |
| `server/` | FastAPI、MCP、任务和数据服务 |
| `integrations/claude/skills/` | 原有内置 Skill |
| `scripts/` | CLI、构建、部署与 Worker 入口 |
| `config/`、`tools/` | 工具定义与实现 |
| `exports/` | 工具和工具集导出文件 |
| `tests/` | 后端回归与隔离运行器 |
| `docs/` | 使用、部署、配置与原工程技术文档 |

密钥、比赛 Token、VPN 配置、运行数据、日志和本地依赖不纳入版本控制。成员邀请方式见[工作台说明](docs/workbench.md#成员协作)。
