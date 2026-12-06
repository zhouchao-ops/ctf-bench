# 工具改进与评测

[文档首页](README.md)

“进化”模块管理工具定义、Skill、Agent 和工具集的改动。它保存候选、测试证据、发布记录和回滚信息。

## 一次工具改动的流程

1. 工具执行失败后，服务记录事件和问题。Claude 可通过 `evolution_context(target)` 读取正式定义与近期失败。
2. 用 `evolution_propose` 或面板提交完整候选定义，说明原因和证据。提交本身不执行候选代码，也不修改正式工具。
3. 管理员在「设置 → 评测集」为目标工具保存用例。每组 2–12 条，每条至少有一个输出断言。
4. 请求评测。缺少依赖时等待工具链安装，否则进入评测队列。
5. 宿主 Worker 在同一不可变镜像上运行基准和候选，回报原始观察；服务按管理员的断言评分。
6. 在面板审阅结果并填写备注后发布。正式工具或评测集已变化时拒绝发布，需要重新提交或评测。
7. 出现问题时在发布记录中回滚。回滚前检查当前定义，防止覆盖后续改动。

管理员在「工具」直接编辑定义不走上述流程；需要交付可追踪的改动时，应使用候选、评测和发布记录。

## 候选状态

| 状态 | 含义与下一步 |
| --- | --- |
| `draft` | 草稿，可编辑并申请评测 |
| `waiting_dependencies` | 缺少 APT 依赖，等待安装 |
| `queued` | 等待 Worker 领取 |
| `evaluating` | Worker 正在执行评测 |
| `passed` | 工具用例全部通过，可审阅发布 |
| `failed` | 评测失败或重试耗尽，查看报告后修正 |
| `review_required` | Skill、Agent 或工具集结构检查通过，需人工审阅 |
| `published` | 已生效 |
| `rejected` | 已拒绝 |
| `rolled_back` | 发布已回滚 |

工具通过行为用例后进入发布审阅；Skill、Agent 和工具集完成结构检查后由管理员审阅内容。

## 编写评测集

下面的评测集适用于[工具配置](tools.md)中的 `my_echo`：

```json
{
  "target": "my_echo",
  "cases": [
    {"id":"basic","arguments":{"text":"hello"},"stdout_equals":"hello\n","exit_code":0,"max_duration_ms":1000},
    {"id":"unicode","arguments":{"text":"你好"},"stdout_equals":"你好\n","exit_code":0,"max_duration_ms":1000}
  ]
}
```

`stdout_equals` 做精确比较，`stdout_contains` 检查包含关系；两者至少设置一项。用例 ID 必须唯一，最长执行时间为 30000 ms。

评测标准由管理接口维护，Agent 无权更改。排队时保存用例版本；发布时重新检查，以免旧结果对应已经变化的标准。

## 仅运行评测 Worker

需要宿主 Docker、已构建镜像和项目 Python 依赖。先在当前终端导出 `KALI_WORKER_TOKEN`；不带 `--project` 的 Worker 不读取项目 `.env`：

```sh
.venv/bin/python -m server.evaluation_worker \
  --url http://localhost:8765 \
  --image kali-toolbox-toolbox:latest --concurrency 2
```

只领取一次可加 `--once`；如果没有排队任务也会退出。镜像必须已经存在，Worker 不自动拉取或构建。需要同时管理依赖时使用[项目模式 Worker](toolchains.md#启动宿主-worker)。

默认评测环境每条用例创建新容器：无网络、只读根文件系统、无宿主挂载、非 root、256 MiB 内存、1 CPU、64 个 PID。单条用例最多 30 秒，整项评测最多约 600 秒；基准与候选使用同一镜像 ID。用例并发默认 2，可设 1–8。

网络靶场、外部数据库、输入文件挂载和额外权限尚未作为评测能力提供。依赖这些条件的线上工具，需要开发专门评测适配器后才能得到有意义的结果。

评测队列持久化，租约默认 900 秒，默认最多领取三次。过期租约的报告被拒绝，避免失联 Worker 覆盖新结果。

## 发布、自动发布和版本

发布会更新正式定义及 MCP 注册。非默认任务已固定的 ToolSpec 保持不变；新任务首次调用时读取新版本。固定内容包括内联 `script`，不包括镜像、外部可执行程序和共享文件。

自动发布默认关闭。通过 `KALI_AUTO_PUBLISH_TOOLS` 指定白名单后，还需满足：

- 存在基准工具并配置了独立管理令牌。
- 候选全部通过，且基准至少有一项未通过。
- 命令、输入 Schema、启用状态、资源锁、目录模式、依赖和输入模式不变，超时不增加。
- 发布时正式版本、评测标准和依赖状态仍有效。

新增工具、Skill、Agent 和工具集不会由该规则自动发布。当前回滚由管理员触发，没有基于线上指标的自动回滚。

## 使用 Claude 生成候选

安装 Hooks 时会安装 `/toolbox-evolve` Skill，可在 Claude 中运行 `/toolbox-evolve my_tool`。宿主也提供有预算的生成脚本：

```sh
python3 scripts/evolve.py --tool my_tool --max-turns 8 --budget-usd 1
python3 scripts/evolve.py --watch --max-jobs 3 --idle-seconds 60 --budget-usd 1
```

先完成 Claude Code 登录，并在终端导出 `KALI_MCP_TOKEN`。脚本不自动读取 `.env`，自定义服务地址用 `--url` 或 `KALI_TOOLBOX_URL`。

每个问题默认最多 8 轮、1 美元预算、300 秒；监听模式达到任务数或空闲时限后退出。脚本在临时目录使用受限 MCP 配置，禁用 Claude 内置工具，仅开放改进、经验和依赖相关接口。它会产生实际模型调用，启动前按所用账户确认可用额度。失败问题可从面板「重新分析」恢复。

## 同步 Skill 和 Agent

发布后的 Markdown 先保存在服务端。导出 `KALI_MCP_TOKEN` 后，先预览再应用到目标项目：

```sh
python3 scripts/sync_claude_artifacts.py --project /absolute/path/to/project
python3 scripts/sync_claude_artifacts.py --project /absolute/path/to/project --apply
```

同步器维护 `.claude/toolbox-artifacts.json`，只修改自己管理且未被用户编辑的文件。发现本地改动时拒绝覆盖；回滚删除产物后，下次同步会删除仍与清单一致的文件。自定义地址用 `--url`。同步后由后续 Claude 会话加载。
