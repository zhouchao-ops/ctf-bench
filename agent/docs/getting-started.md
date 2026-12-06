# 安装与首次使用

[文档首页](README.md)

## 环境要求

运行完整工具环境需要 Docker Engine 与 Compose 插件，或包含二者的 Docker Desktop。初始化脚本还需要宿主机 Python 3。首次构建需要下载前端依赖、Python 依赖及 Kali 软件包。

只运行 Docker 服务不需要在宿主机安装 Node.js 或项目 Python 依赖。使用宿主 Worker、开发脚本和测试时，再按[开发指南](development.md)准备 Python 3.12+、uv 和 Node.js。

```sh
docker version
docker compose version
python3 --version
```

## 配置环境变量

在项目根目录初始化配置；已有 `.env` 会保留：

```sh
./scripts/setup.sh
chmod 600 .env
```

`setup.sh` 自动生成三枚不同的随机令牌：`KALI_MCP_TOKEN` 供 MCP 客户端使用，`KALI_ADMIN_TOKEN` 供需要认证的管理接口使用，`KALI_WORKER_TOKEN` 供宿主 Worker 使用。网页按内网部署要求默认无需登录。按需调整端口和并发数，完整说明见[配置参考](configuration.md)。

## 启动并检查服务

```sh
./scripts/setup.sh
docker compose up -d --build
docker compose ps
curl --fail http://localhost:8765/health
```

`setup.sh` 创建 `workspace/` 并保留已有 `.env`。以下地址使用默认端口 8765。

健康检查应返回：

```json
{"status":"ok"}
```

如果构建或启动失败，先查看日志：

```sh
docker compose logs --tail=100 toolbox
```

构建和启动问题见[故障排查](troubleshooting.md)。

## 在面板完成第一次调用

1. 打开 <http://localhost:8765>。
2. 页面会直接进入调度工作台，无需填写令牌。
3. 进入「工具」，搜索 `workspace_list`，点击运行。
4. 在结果中确认状态为成功，再到「执行记录」查看参数、输出和耗时。

工作台默认免登录访问。MCP 和 Worker 接口仍使用独立令牌。`workspace_list` 列出容器 `/workspace`，对应仓库中的 `workspace/`；空目录也是正常结果。

## 使用启明 CLI

先按[工作台说明](workbench.md)配置服务端模型及智能体运行环境，再连接同一任务服务：

```sh
python3 scripts/qiming.py --url http://localhost:8765
```

支持 `/new`、`/tasks`、`/use ID`、`/stop`、`/quit`。`scripts/qiming.sh` 启动启明 CLI；原 `scripts/claude.sh` 与 `scripts/xingyun.sh` 保留为兼容入口。

## 连接外部 MCP 客户端

在目标客户端配置以下服务，并在客户端环境中导出 `KALI_MCP_TOKEN` 与 `KALI_TASK_ID`：

```json
{
  "mcpServers": {
    "kali-toolbox": {
      "type": "http",
      "url": "http://localhost:8765/mcp",
      "headers": {
        "Authorization": "Bearer ${KALI_MCP_TOKEN}",
        "X-Task-Id": "${KALI_TASK_ID}"
      }
    }
  }
}
```

保留环境变量占位符，避免将令牌写入项目配置。Claude Code 对 HTTP MCP、项目配置和变量展开的规则见[官方 MCP 文档](https://code.claude.com/docs/en/mcp)。修改服务端口后，需要同步修改这里的 URL；客户端配置不会自动改写。

服务端动态更新工具定义。客户端仍显示旧列表时，在 `/mcp` 中重新连接；既有任务的版本固定规则见[功能与日常使用](usage.md)。

## 其他 MCP 客户端

| 项目 | 值 |
| --- | --- |
| 传输方式 | Streamable HTTP |
| 服务端点 | `http://localhost:8765/mcp` |
| 认证头 | `Authorization: Bearer <KALI_MCP_TOKEN>` |
| 可选任务头 | `X-Task-Id: lab-session` |

不同客户端的配置格式可能不同，以上表格是服务端要求。服务没有提供 stdio 启动入口。任务头缺失或无效时使用 `default`；客户端无需实现实验性 Tasks 协议即可调用长任务，流程见[执行与输出](execution.md)。

## 按需安装 Claude Hooks

当同一 Claude 会话内有多个 Agent，或需要补充失败事件时，可安装项目 Hooks：

```sh
python3 scripts/install_claude_hooks.py --project /absolute/path/to/project
```

安装器合并目标项目的 `.claude/settings.local.json`，保留其他配置，同时安装 `toolbox-evolve` Skill。Hooks 为命令工具补充 `_context`，并发送有限的失败事件；它们不授予工具权限。未安装 Hooks 时，服务端仍会记录自身工具执行失败。

Hook 命令引用本仓库的绝对路径，移动仓库后需检查旧路径。事件字段取决于客户端提供的上下文，细节见[Claude Code Hooks 文档](https://code.claude.com/docs/en/hooks)。

## 停止服务

```sh
docker compose down
```

命名卷和 `workspace/` 会保留。服务关闭会取消未完成执行，因此先查看「执行记录」并等待必要任务结束。后续启动使用 `docker compose up -d`；升级和备份见[部署与维护](operations.md)。
