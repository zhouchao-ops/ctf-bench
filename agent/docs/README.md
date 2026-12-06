# 文档首页

第一次运行项目，从[安装与首次使用](getting-started.md)开始。其余文档按使用、维护和开发分类。

## 使用项目

| 文档 | 内容 |
| --- | --- |
| [工作台说明](workbench.md) | 网页、CLI、数字人、原有 Skill 与开发验证 |
| [安装与首次使用](getting-started.md) | 环境要求、启动检查、直接进入工作台、MCP 接入、Claude Hooks |
| [功能与日常使用](usage.md) | 页面职责、工作区、工具集、任务版本、经验与知识库 |
| [工具配置](tools.md) | 默认工具目录、ToolSpec 字段、可选参数、内联脚本、JSON 标准输入 |
| [执行与输出](execution.md) | 后台任务、增量日志、取消、超时、重启行为 |
| [二进制运行与调试](binary-tools.md) | 本机/QEMU 执行、NumPy、Unicorn、GDB |
| [工具改进与评测](evolution.md) | 候选、评测集、发布、回滚、Skill/Agent 同步 |
| [经验库与 AI 审核](experience-review.md) | 模型配置、审核流程、合并、失败恢复 |
| [历史 CVE 库](cves.md) | 资料维护、JSON 导入、CVE 查询工具与接口 |
| [Claude Skills](claude-skills.md) | 镜像内置 Skills、后台查看与启停、添加与更新 |

## 配置与维护

| 文档 | 内容 |
| --- | --- |
| [构建与启动镜像](container-builds.md) | 两套构建脚本、Claude Code 自动启动及 Prompt 配置 |
| [配置参考](configuration.md) | 环境变量、令牌角色、Compose 传值方式 |
| [工具链与 Worker](toolchains.md) | 依赖安装、镜像切换、数据库客户端示例 |
| [导入与导出](import-export.md) | 分模块迁移工具、工具集、经验、CVE 和评测集 |
| [部署与维护](operations.md) | 数据位置、升级、备份恢复、种子同步 |
| [故障排查](troubleshooting.md) | 按症状排查连接、执行和后台任务问题 |

## 开发项目

| 文档 | 内容 |
| --- | --- |
| [项目架构](architecture.md) | 模块职责、调用链、数据和并发约束 |
| [开发指南](development.md) | 本地环境、测试、工具和检索适配器扩展、后续开发方向 |
| [接口参考](api.md) | REST 路由、MCP 工具、认证和调用示例 |
| [项目审查](review.md) | 代码审查发现、验证结果和待改进项 |

除特别说明，命令均在仓库根目录执行，地址使用默认端口 `8765`。文档中的默认工具来自仓库种子配置；运行实例经过编辑或升级后，工具列表可能不同。

文档按入门步骤、操作指南、配置参考和实现说明分开组织，参考了 [Diátaxis](https://diataxis.fr/) 的分类，以及 [Docker Compose](https://docs.docker.com/compose/gettingstarted/)、[uv](https://docs.astral.sh/uv/guides/projects/) 和 [FastAPI](https://fastapi.tiangolo.com/tutorial/) 文档的步骤与示例写法。项目行为以仓库代码为依据。
