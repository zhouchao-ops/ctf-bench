# 启明

面向复杂网络环境的自主漏洞挖掘与风险验证智能体

现有 ai 服务器部署请参阅[手动启动与验证](ai-startup.md)。

## 使用

打开服务的 `/#agent`，在「任务指令」中输入目标并发送。任务执行时可以停止；结束后可以追加指令。记录会持久保存，刷新页面后继续读取。

先在 `/#settings/model` 选择接口模式、API 地址、Key 与模型。支持手动输入、获取模型列表，以及粘贴 `export ANTHROPIC_*` 或 `export OPENAI_*` 配置行。保存后下次任务生效，无需重启；两种协议都经过真实 DeepSeek 续聊、工具调用和压缩验证。具体步骤见[手动启动与验证](ai-startup.md)。

比赛接入使用原有 `tsec-benchmark` Skill，通过对话提供比赛地址及所需凭据，并明确要求检查连接或执行任务。没有专用比赛连接表单、额外比赛调度器或自动开赛动作。内置 Skill 的内容及启停机制保持原样。

数字人根据实际事件切换待机、思考、读题、获取提示、场景操作、提交成功、提交失败七种状态，支持全屏和悬浮显示。提交结果由工具的结构化反馈驱动；普通任务完成不会被标记为 Flag 提交成功。

CLI 与网页共用同一任务服务：

```sh
python3 scripts/qiming.py --url http://localhost:8765
```

CLI 支持 `/new`、`/tasks`、`/use ID`、`/export [ID] [路径]`、`/stop`、`/quit`；`--export` 可加 `--chain` 导出整个会话。服务地址也可通过 `QIMING_URL` 设置。`scripts/xingyun.py`、`scripts/xingyun.sh`、`scripts/claude.sh` 保留为兼容入口；容器中可使用 `qiming` 命令。

## 任务与会话

每次追加指令仍会有独立的运行记录（保留每轮日志），但任务列表按 `parent_id` 链聚合成一个会话，卡片显示会话根 ID、最新状态和轮数。点击卡片进入最新一轮；继续指令会追加到同一会话，不会在列表里新增一张卡片。

## 任务记录导出

默认下载可读报告，需要原始数据时再下载 ZIP：

- 网页：工作台「启明」每个会话卡片右下角有「报告」和「ZIP」两个按钮；任务详情页有「下载报告」「原始 ZIP」。报告默认导出整个会话链。
- CLI：`python3 scripts/qiming.py --url http://localhost:8765 --export <任务ID> --report -o report.md`；`--format md|html` 选择格式；不加 `--report` 则下载 ZIP；`--chain` 导出整个会话。交互模式使用 `/report [任务ID] [路径]` 或 `/export [任务ID] [路径]`。
- REST：`GET /api/agent/tasks/{id}/export` 返回 ZIP；加 `?format=md` 或 `?format=html` 直接返回报告；`?chain=true` 导出整个会话；`?raw=false` 跳过原始 Claude Code JSONL。

报告包含任务/会话概要、每一轮的指令、每一步的助手文本、工具名、参数和结果、最终结果；超长参数/结果会截断并提示查看原始数据。ZIP 内含 `report.md`、`report.html`，以及原始 `task.json`、`activity.jsonl`、`terminal.log`、`raw.jsonl`、工具运行输出、`runs.json` 和 `manifest.json`；会话 ZIP 还为每个 turn 保留 `tasks/<id>/` 并附带 `session.json`。导出内容可能包含 API token、比赛 token 或 flag，按敏感数据处理。接口沿用 `/api/agent` 的访问策略；若工作台暴露到不可信网络，应在外层加认证。

## 本地开发

需要 Python 3.12+、uv 和 Node.js。初始化配置与安装依赖：

```sh
./scripts/setup.sh
uv sync --group dev
cd web
npm ci
npm run build
cd ..
uv run uvicorn server.app:create_app --factory --host 127.0.0.1 --port 8765
```

模型配置保存在 `data/model-service.json`，权限 `600`，不进入版本库。首次启动兼容迁移现有 `ANTHROPIC_*` 或 `OPENAI_*` 环境配置；之后网页设置优先。原运行时需独立安装；启用 `KALI_CLAUDE_ENABLED=true` 并用 `KALI_CLAUDE_COMMAND` 指向可执行程序。服务端 MCP 地址由 `KALI_AGENT_SERVICE_URL` 指定，默认 `http://127.0.0.1:8765`。完整容器部署步骤见[构建与启动镜像](container-builds.md)。

工作台按内网部署要求默认无需登录（`KALI_CONSOLE_NO_AUTH=true`）；MCP 与 Worker 继续使用各自的令牌。凭据仅保存在部署环境，不写入前端或仓库。不要在源码、测试、截图中保存实际比赛 Token。

## 开发验证

```sh
uv run pytest
cd web
npm run build
```

浏览器回归使用隔离数据目录与固定测试运行器，不调用模型或比赛平台：

```sh
QIMING_UI_TEST=1 QIMING_TEST_PORT=8892 uv run python tests/serve_console.py
```

另一个终端执行：

```sh
cd web
E2E_BASE_URL=http://localhost:8892 npx playwright test claude-tasks.spec.ts model-settings.spec.ts
```

## 代码边界

`server/runner.py`、MCP 协议桥、工具任务管理、Skill 加载器及内置 Skill 保持不变。工作台通过 `/api/agent` 调用任务服务。底层仍为 Claude Code：任务包装层改用原生会话持久化与恢复，支持自动和手动压缩；更换模型服务时使用有限历史建立新会话。新增的模型接入层负责 Anthropic 转发与 OpenAI Chat Completions 协议转换，不实现另一套解题循环，不修改比赛策略。每个运行任务使用临时接入凭据，真实 API Key 留在服务端。

批量任务原始事件日志按 `KALI_LOG_LIMIT` 轮转，最多保留当前文件和两个旧分片；不会因累计日志达到 16 MB 停止正常任务。单个异常大事件仍有防护上限。原生会话、可读记录与数字人事件分别保存；完整执行过程仍应定期归档。长文本在网页可展开或折叠。

## 成员协作

仓库管理员在 GitLab 项目的「Manage → Members → Invite members」中添加成员用户名，日常开发选 Developer，需要管理仓库时选 Maintainer。成员先登录一次 Git USTC，再提供其用户名即可添加；已有账号的成员也可通过邮箱邀请。
