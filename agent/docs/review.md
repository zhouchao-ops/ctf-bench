# 项目审查

[文档首页](README.md)

审查日期：2026-09-29。范围包括服务端、前端、种子配置、部署文件、脚本和测试；本次修改限于 README 与 docs。

## 验证结果

| 检查 | 结果 |
| --- | --- |
| `.venv/bin/pytest -q` | 172 项通过 |
| `.venv/bin/ruff check server tests scripts tools` | 通过 |
| `npm --prefix web run build` | TypeScript 检查及前端构建通过 |

本次未执行真实 Docker 工具回归、浏览器端到端测试、依赖安装和外部模型调用。交付环境按[验收清单](operations.md#交付验收)补充验证。

## 待改进项

| 优先级 | 事项 | 依据与建议 |
| --- | --- | --- |
| 高 | 浏览器经验库测试与现页面不一致 | `web/tests/evolution.spec.ts` 仍操作「验证」按钮，当前详情页使用「重新审核」。更新用例及测试数据 |
| 高 | 工具合并可能改变旧工作目录 | `Registry.parse` 将未声明目录模式的旧工具设为 `shared`，`merge_tools.py` 直接用 ToolFile 校验时默认 `task`。合并写回前保留旧目录语义，增加回归用例 |
| 中 | 浏览器测试令牌默认值不适用独立角色 | `console.spec.ts` 回退读取 MCP 令牌，管理接口需要管理令牌。统一为显式测试配置 |
| 中 | 二进制工具定义重复维护 | `config/tools.yaml` 和 `config/binary-tools.yaml` 保存同组工具。增加一致性检查或统一来源 |
| 中 | 系统环境尚未完整锁定 | Kali 基础镜像使用 rolling 标签，APT 包多数未固定版本。正式交付保存镜像 ID、镜像文件和依赖清单 |

## 已修正文档内容

更新了可选参数组说明、默认工具数量、知识库适配器状态、环境变量传入方式和测试入口。README 统一为项目介绍、核心功能、启动接入及文档目录；详细内容按使用、配置维护和开发拆分。
