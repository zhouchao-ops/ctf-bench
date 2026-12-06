# 开发指南

[文档首页](README.md)

## 本地环境

使用 Python 3.12+、uv 和 Node.js 24。Node.js 24 与前端构建镜像一致；依赖版本以仓库锁文件为准。

```sh
uv sync --locked --group dev
./scripts/setup.sh
npm --prefix web ci
./scripts/dev.sh
```

另开终端：

```sh
npm --prefix web run dev
```

后端监听 `127.0.0.1:8765`，前端开发页为 <http://localhost:5173>，Vite 将 `/api` 和 `/health` 代理到后端。Docker 服务占用同一端口时，先停止该服务或为开发环境修改端口及代理。

本地模式使用仓库 `data/` 与 `workspace/`，命令在宿主系统执行。缺少 Kali 命令或 `/app/tools` 路径在宿主不存在属于环境差异；完整工具运行请用 Docker。宿主 Worker 支持 Unix 文件锁和信号，Windows 环境建议使用 WSL。

`uv sync --locked` 校验锁文件，不在日常安装时改写依赖解析。uv 的环境与依赖管理用法见[官方项目指南](https://docs.astral.sh/uv/guides/projects/)。

## 修改应放在哪里

| 开发任务 | 主要入口 | 验证重点 |
| --- | --- | --- |
| 增加 CLI 工具 | `config/tools.yaml`、`tools/` | Schema、argv、超时、依赖和目录 |
| 修改输出或调度 | `runner.py`、`output.py`、`tasks.py` | 并发、取消、日志截断、重启恢复 |
| 增加 REST/MCP 能力 | 路由文件、`mcp.py`、`web/src/lib/api.ts` | 角色权限、请求类型、错误语义 |
| 扩展前端页面 | `pages/`、`components/`、`navigation.ts` | 导航、加载和错误状态、小屏布局 |
| 接入知识库 | `knowledge.py`、`extensions.py` | 返回结构、超时和来源配置 |
| 改进经验检索 | `experience.py`、`ExperienceReviewer.select_related` | scope/版本/过期过滤、候选召回和并发一致性 |
| 新评测环境 | `DockerSandbox`、`evaluate_job` | 基准与候选条件一致、资源清理、租约 |
| 修改存储 | `store.py` 及对应领域模块 | 旧库升级、事务、历史保留与恢复 |

## 增加命令工具

1. 先确认镜像是否已有可执行程序，能用原生命令时保留它的退出码和错误输出。
2. 写 ToolSpec，明确输入校验、默认值、目录模式及依赖。需要转换逻辑时写包装脚本或内联 `script`。
3. 在隔离开发数据目录或临时测试环境中验证正常输入、错误输入、超时及输出。
4. 检查并发时是否共用文件或端口，必要时加资源锁。
5. 加入种子并更新[工具目录](tools.md)，已有实例按[种子同步](operations.md#同步种子工具)迁移。

ToolSpec 语法和示例见[工具配置](tools.md)。改变工具输入 Schema 或默认目录可能影响已有客户端，交付时应明确迁移方式。修改四个二进制执行工具时，同时核对 `config/tools.yaml` 与 `config/binary-tools.yaml` 中的定义。

## 扩展知识库检索

适配器实现异步 `search(query, limit, config) -> list[Document]`，由 `server/extensions.py` 注册。下面是可在本地运行的演示适配器；实际项目中将内存记录替换为检索服务：

```python
from server.knowledge import Document, Knowledge

class DemoAdapter:
    async def search(self, query: str, limit: int, config: dict) -> list[Document]:
        documents = config.get("documents", [])
        matches = [row for row in documents if query.casefold() in row["text"].casefold()]
        return [Document(**row) for row in matches[:limit]]

def register_knowledge(knowledge: Knowledge) -> None:
    knowledge.register("demo", DemoAdapter())
```

将示例合并到 `server/extensions.py`，重启本地服务或重建镜像，然后在「设置 → 知识源」选择 `demo`，启用并填写：

```json
{"documents":[{"id":"intro","text":"Kali Toolbox 使用 MCP 调用命令工具。"}]}
```

搜索 `MCP` 应返回该文档。统一入口限制查询最多 4000 字符、结果 1–50 条和检索超时 30 秒。实际适配器需自行验证配置；同步 SDK 应通过 `asyncio.to_thread` 调用，避免阻塞事件循环。

连接密钥由适配器读取服务环境变量，知识源配置保存变量名。Docker 需显式传入新增环境变量。

## 后端检查与前端构建

```sh
.venv/bin/pytest -q
.venv/bin/ruff check server tests scripts tools
npm --prefix web run build
```

后端测试使用临时目录、SQLite 和模拟供应商，覆盖执行、隔离、版本、发布回滚、工具链、经验审核及 Hooks。`npm run build` 包含 TypeScript 检查和 Vite 生产构建；浏览器及真实容器测试见下文。

按改动选择测试文件：

| 范围 | 测试 |
| --- | --- |
| 服务与工具 Schema | `test_service.py`、`test_seed_tools.py` |
| 并发、目录、实时输出 | `test_tasks.py`、`test_live_output.py` |
| 候选、发布、回滚 | `test_evolution.py` |
| 经验和模型审核 | `test_experience_review.py` |
| Claude 集成 | `test_claude_integration.py` |
| 依赖安装与二进制包装 | `test_toolchains.py`、`test_binary_tools.py` |

## MCP 联通检查

服务运行、Python 依赖就绪后执行：

```sh
.venv/bin/python scripts/smoke.py
```

脚本读取 `.env`，连接实际 MCP 并调用 `workspace_list`，会新增执行记录。自定义端口时设置 `KALI_PUBLIC_URL=http://localhost:<端口>`，脚本不会从 `PORT` 自动推导 URL。

## 浏览器测试

浏览器测试会新增、编辑和删除数据，应使用临时服务。先构建前端，再在一个终端启动：

```sh
.venv/bin/python tests/serve_console.py
```

另一个终端执行：

```sh
E2E_BASE_URL=http://localhost:8891 \
E2E_TOKEN=ui-admin-test-token-1234567890 \
npm --prefix web run test:e2e
```

测试配置使用本机 Chrome，产物写入 `artifacts/playwright/`。`E2E_TOKEN` 必须显式设置为测试管理令牌：旧测试的回退逻辑会从 `.env` 读取 MCP 令牌，分离角色后该令牌不能访问管理 API。

经验库浏览器用例仍使用旧版「验证」流程，需更新为现有审核流程，见[项目审查](review.md)。

## 容器内回归

`tests/binary/Dockerfile` 用于真实 QEMU、NumPy、Unicorn 和 GDB；`tests/native/Dockerfile` 用于本地 MariaDB、Redis。先准备默认名称的基础镜像，再分别构建：

```sh
docker build -f tests/binary/Dockerfile -t toolbox-binary-check .
docker run --rm --network none --read-only --tmpfs /tmp \
  --cap-drop ALL --security-opt no-new-privileges toolbox-binary-check

docker build -f tests/native/Dockerfile -t toolbox-native-check .
docker run --rm --network none \
  --cap-drop ALL --security-opt no-new-privileges toolbox-native-check
```

测试镜像构建需要联网下载软件包，运行阶段使用本地生成的程序或数据库。二进制测试可用 `--build-arg TOOLBOX_TEST_IMAGE=<镜像>` 选择基础镜像；数据库测试当前固定默认镜像名。使用工具链派生镜像时，应让测试基础镜像与交付镜像保持一致。

## 进一步开发的顺序

| 方向 | 现状 | 建议完成标准 |
| --- | --- | --- |
| 交付回归 | 后端测试完整度较高，部分 UI 用例落后 | 更新审核交互测试，使用临时环境执行完整验收 |
| 配置迁移 | 通过文件合并更新工具，缺少差异预览 | 增加预览和迁移版本，保留旧目录语义及自定义工具 |
| 经验检索 | 词项召回后由模型复核 | 加入混合检索及离线数据集，比较召回率和错误合并率 |
| 评测靶场 | 默认无网络和输入挂载 | 定义可复现 fixture、隔离网络和回收策略，记录环境摘要 |
| 工具描述来源 | 二进制定义有独立副本 | 建立单一来源或一致性检查，防止参数漂移 |
| 多用户/多实例 | 当前依赖可信用户和单进程内存状态 | 先实现资源授权、共享队列、状态通知和并发冲突测试 |
| 可复现发布 | 应用依赖有锁，系统镜像未固定 | 固定 digest、记录包版本并保存构建镜像与验收报告 |
