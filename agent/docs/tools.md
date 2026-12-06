# 工具配置

[文档首页](README.md)

## 默认工具目录

[config/tools.yaml](../config/tools.yaml) 包含 30 个默认启用的命令工具。首次启动复制到数据目录后，运行实例可以独立增删和修改，因此实际列表以面板或 MCP `tools/list` 为准。

| 类别 | 工具标识 | 功能 |
| --- | --- | --- |
| 信息搜集 | `dns_lookup`、`whois_lookup` | DNS 记录、域名注册信息 |
| 端口与服务 | `nmap_port_scan`、`nmap_service_scan`、`nmap_script_scan` | TCP 连接扫描、服务识别、NSE 脚本 |
| Web 信息搜集 | `subdomain_enum`、`web_fingerprint` | 子域名枚举、技术指纹 |
| HTTP 与目录测试 | `http_request`、`gobuster_dir`、`ffuf_fuzz` | 自定义请求、目录枚举、模糊测试 |
| Web 安全测试 | `sqlmap_get`、`sqlmap_post`、`nikto_scan` | SQL 注入测试、Web 配置及已知问题检查 |
| 口令测试 | `hydra_login`、`hydra_http_post`、`john_crack`、`john_show` | 在线登录测试、离线口令恢复及结果读取 |
| 文件与二进制分析 | `file_type`、`strings_extract`、`elf_view`、`disassemble`、`checksec`、`binwalk_scan`、`r2_functions` | 文件类型、字符串、ELF、反汇编、保护检查和函数分析 |
| 执行与调试 | `bin_run`、`python_run`、`unicorn_elf_run`、`gdb_x86_64`、`rop_gadgets` | 程序运行、Python、指令模拟、GDB 和 ROP 分析 |
| 工作区 | `workspace_list` | 列出共享输入文件 |

`db_client` 是 [config/db_client.yaml](../config/db_client.yaml) 提供的独立配置，**未纳入默认种子**。数据库客户端软件包已列入运行依赖清单，但安装命令与注册工具是两件事，接入方法见[工具链与 Worker](toolchains.md)。[config/binary-tools.yaml](../config/binary-tools.yaml) 是四个二进制执行工具的独立配置副本，服务启动只读取 `KALI_TOOLS_FILE` 指定的种子。

容器还提供系统 Python 库，包括 pwntools、Capstone、Unicorn、NumPy、pyelftools、requests 和 Flask。Nmap 默认采用 `-sT` TCP 连接扫描，不要求原始套接字权限。

## 新建一个工具

在「工具 → 添加工具」填写名称、唯一标识、描述和可执行程序。参数按 argv 拆开，每项一行。工具描述会发送给 MCP 客户端，应说明适用任务、输入格式和主要限制。

以下 YAML 表示一个完整 ToolSpec，可用于理解字段或写入种子文件的 `tools` 数组：

```yaml
name: my_echo
title: 文本回显
description: 返回输入文本，用于检查工具调用链。
group: 自定义
command: printf
args: ['%s\n', '{{text}}']
input_schema:
  type: object
  properties:
    text:
      type: string
      title: 文本
      maxLength: 4096
  required: [text]
  additionalProperties: false
timeout: 20
workspace_mode: task
enabled: true
```

保存后用 `{"text":"hello"}` 运行，应得到 `hello` 和换行。保存会立即更新正式工具及 MCP 注册；对于正在使用的工具，建议通过[候选评测](evolution.md)验证改动后再发布。

## ToolSpec 字段

| 字段 | 默认值或限制 | 说明 |
| --- | --- | --- |
| `name` | 必填，最多 64 字符 | 小写字母开头，后接小写字母、数字或下划线；编辑时不能改名 |
| `title` | 必填，1–80 字符 | 面板显示名称 |
| `description` | 必填，1–1000 字符 | 发送给 MCP 客户端的用途说明 |
| `group` | `自定义` | 列表分组，最多 40 字符 |
| `command` | 必填 | 可执行程序名或路径，不是一整条 shell 命令 |
| `args` | `[]`，最多 64 项 | 字符串参数或条件参数组 |
| `script` | 空，最多 64000 字符 | 可选内联 Python 脚本，参与版本快照 |
| `input_schema` | 空对象 Schema | 顶层须为 `object`，并设置 `additionalProperties: false` |
| `timeout` | `20`，1–3600 秒 | 执行器硬超时 |
| `enabled` | `true` | 是否注册到 MCP 并允许新调用 |
| `workspace_mode` | 新建默认 `task` | `task` 或 `shared`，见[工作目录](usage.md#工作区与文件) |
| `resource_locks` | `[]`，最多 16 个 | 同名锁使相关工具调用串行 |
| `dependencies.apt` | `[]` | APT 包名或 `包名=版本` |
| `input_mode` | `argv` | `json_stdin` 时另将完整参数对象写入标准输入 |

`knowledge_search` 以及 `toolbox_`、`evolution_`、`experience_` 前缀为保留名称。参数名采用与工具名相同的字符规则；参数类型仅支持 `string`、`integer`、`number`、`boolean`。需要结构化内容时，可用字符串传递 JSON 并由脚本解析。

## 参数模板与可选参数

`{{参数名}}` 从校验后的输入取值。Schema 中的 `required` 决定必填项，`default` 为省略的参数补默认值；显式提供的值仍需通过 Schema 验证。

CLI 的选项和值需要一起出现时，使用条件参数组：

```yaml
args:
  - fixed
  - when: count
    args: ['--count', '{{count}}']
  - when: verbose
    args: ['--verbose']
input_schema:
  type: object
  properties:
    count: {type: integer, minimum: 0}
    verbose: {type: boolean, default: false}
  additionalProperties: false
```

省略 `count` 时整组不传；`count: 0` 仍传入 `--count 0`。布尔条件只有 `true` 时启用参数组。字符串显式传 `""` 时保留空字符串。

单独的 `{{optional}}` 或 `--option={{optional}}` 缺值时可省略。不要把可选值写成 `['--option', '{{optional}}']`，这种形式可能留下悬空选项，执行器会要求改成条件组。面板提供「添加可选参数组」入口。

所有参数由 `create_subprocess_exec` 直接传给进程。`|`、`>`、`$()` 不会被当作 shell 语法处理；外部程序自身仍会解释选项，应通过 Schema、明确的参数结构和必要的 `--` 约束输入。

## Python 处理脚本

参数转换或结果整理较复杂时，可以把脚本放入 `tools/`，通过 `/app/tools/<文件名>.py` 调用。修改该文件后需要重建镜像。外部脚本内容不随 ToolSpec 固定版本。

需要让代码和工具定义一同版本化时，使用 `script`。此时 `command` 只能是 `python3` 或 `/usr/bin/python3`：

```yaml
name: json_echo
title: JSON 输入回显
description: 从标准输入读取参数，返回 JSON。
command: /usr/bin/python3
input_mode: json_stdin
script: |
  import json
  import sys
  values = json.load(sys.stdin)
  print(json.dumps({"text": values["text"]}, ensure_ascii=False))
input_schema:
  type: object
  properties:
    text: {type: string}
  required: [text]
  additionalProperties: false
```

容器中 `python3` 默认使用应用虚拟环境，`/usr/bin/python3` 使用系统环境。需要 APT 安装的 NumPy、pwntools 等库时，使用系统 Python。Runner 不继承服务的完整环境变量，仅提供 PATH、任务目录、输入目录和基础编码配置。

`json_stdin` 将参数对象写入标准输入，不会取消已有 `args` 的处理，也不会自动脱敏执行记录。

## 依赖、锁和配置生效

用 `dependencies.apt` 声明工具需要的包，缺失时执行会被拒绝；安装请求由宿主 Worker 处理。例如 `redis-cli` 对应 `redis-tools`。

`resource_locks: [shared_cache]` 会使使用同名锁的工具串行。锁只在单个服务进程内有效，无法约束绕过 Runner 的外部程序。

种子配置与运行配置分开管理。修改 `config/tools.yaml` 不会覆盖已经存在的 `/data/tools.yaml`；新增、覆盖和删除的同步方式见[部署与维护](operations.md#同步种子工具)。
