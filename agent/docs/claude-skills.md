# Claude Skills

[文档首页](README.md)

Claude Code 镜像包含 `integrations/claude/skills/` 下的 Skills 及其配套文件。普通 MCP 镜像不安装这些 Skills。

## 在后台查看与启停

进入「工具与扩展 → Skills」，可以搜索、按启用状态筛选、查看 `SKILL.md` 和配套文本文件，或启用、停用 Skill。标记「手动调用」的 Skill 不由模型自动触发，需要在 Prompt 中使用 `/skill-name`。

启停状态保存在数据卷中，重建容器后保留。新启动的任务按当前状态加载；已经运行的任务可能已读入 Skill 内容。

## 镜像内置 Skills

| Skill | 用途 |
| --- | --- |
| `kali-toolbox-ops` | MCP 调用、任务目录、输出读取、超时约定，以及 CVE 库与经验库的分工 |
| `web-exploit` | Web 靶场的分析与验证思路 |
| `binary-exploit` | 二进制分析、逆向、运行与调试思路 |
| `tsec-benchmark` | TSec 靶场任务调度及结果汇总 |
| `toolbox-evolve` | 根据失败记录提出工具及集成改进候选，需手动调用 |

## 添加与更新

每个 Skill 使用独立目录：

```text
integrations/claude/skills/example/
├── SKILL.md
├── references/
└── scripts/
```

`SKILL.md` 开头使用 YAML 元数据，至少填写 `description`；目录名使用小写字母、数字和连字符。格式与调用方式见 [Claude Code Skills 文档](https://code.claude.com/docs/en/skills)。修改源文件后，运行 `./scripts/build-claude.sh` 并更新容器，命令见[更新 Skills 与本地镜像](container-builds.md#更新-skills-与本地镜像)。后台用于查看与启停，文件内容在仓库中维护。

镜像中的源文件位于 `/app/integrations/claude/skills/`。启动时，服务在 `/data/claude-skills/.claude/skills/` 为已启用项建立链接，并接入 Claude 配置目录；任务通过 `--add-dir` 显式加载。默认允许的工具包含 `Skill`。

自定义命令中的 `--disable-slash-commands`、`--safe-mode` 或禁用 `Skill` 工具的规则可能阻止调用。后台的开关控制安装状态，不覆盖这些显式限制。
