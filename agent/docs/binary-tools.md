# 二进制运行与调试

[文档首页](README.md)

默认种子提供以下四个执行工具，可在面板或通过 MCP 调用。输入文件放在共享工作区 `workspace/`，容器路径为 `/workspace`。完整参数见 [config/binary-tools.yaml](../config/binary-tools.yaml)。

| 工具 | 用途 | 参数 timeout 默认 / 上限 | 执行器硬超时 |
| --- | --- | --- | --- |
| `bin_run` | 本机程序、QEMU x86-64 完整运行 | 10 / 300 秒 | 330 秒 |
| `python_run` | Python、NumPy 向量化搜索 | 120 / 1800 秒 | 1830 秒 |
| `unicorn_elf_run` | ELF 指令级模拟、局部函数和轨迹 | 10 / 120 秒 | 150 秒 |
| `gdb_x86_64` | QEMU + GDB 命令会话 | 30 / 300 秒 | 330 秒 |

## 完整运行

```json
{"path":"chall","arguments":"\"two words\" 42","stdin":"hello\n","timeout":30}
```

`bin_run` 在 ARM64 容器上识别 x86-64 ELF，自动使用
`qemu-x86_64 -L /usr/x86_64-linux-gnu`。可设置 `engine: qemu_x86_64` 强制使用，
或 `engine: native` 强制本机执行。`sysroot` 可换为其他 guest 根目录。
`libc6-amd64-cross` 提供加载器、libc 和 libm；目标额外依赖的 libstdc++ 等仍需补齐。

`stdin_encoding` 可用 `escaped`（默认，将文字 `\n`、`\t` 转为控制字符）、
`text`（不转换）、`hex`、`base64`。命令参数按引号切分，不通过 shell 展开。
二进制工具在任务工作目录执行，相对输入文件先查当前目录，再查 `/workspace`。
退出码保留；包装脚本超时返回 124，输出可从执行记录或 `toolbox_run_output` 读取。执行状态的区别见[执行与输出](execution.md#超时取消与重启)。

## NumPy

```json
{"code":"import numpy as np\na = np.arange(16_000_000, dtype=np.uint32)\nprint(np.count_nonzero((a & 127) == 65))","timeout":120}
```

使用 `/usr/bin/python3`，因此 APT 安装的 NumPy 可直接导入。较复杂的搜索建议分块，
避免中间矩阵超过容器内存。BLAS/OMP 默认单线程，避免多个工具并发时重复占满 CPU。
Python 工具保留原来的共享工作目录，方便已有脚本读取工作区文件。

## Unicorn

```json
{"path":"chall","max_instructions":200000,"trace_limit":64,"stdin":"hello\n"}
```

返回 JSON：`stop_reason`、`exit_code`、`instructions`、寄存器、末尾指令地址与机器码、
stdout/stderr（同时提供 base64）、内存读取结果及限制说明。
到达步数上限时报告 `instruction_limit`。
`trace_limit: 0` 关闭轨迹保留；总映射最多 128 MiB，输出各最多 64 KiB。

局部函数调用：

```json
{"path":"chall","mode":"function","entry":"0x401200","registers":"{\"rdi\":20,\"rsi\":22}","breakpoints":"0x401220,0x401240"}
```

`mode: function` 设置符合 SysV 对齐的返回栈，函数返回时报告 `return`，返回值在 `rax`。
断点和 `until` 在目标指令执行前停止。`entry`、断点、内存地址均为加载后的虚拟地址；
ET_DYN 默认加载基址 `0x400000`，可用 `load_base` 修改；ET_EXEC 保留原虚拟地址。

`memory` 和 `inspect` 是 JSON 字符串：

```json
{"memory":"[{\"address\":\"0x600000\",\"size\":4096,\"map\":true,\"hex\":\"414200\"}]","inspect":"[{\"address\":\"0x600000\",\"size\":16}]"}
```

省略 `map` 时只修改已有映射。`registers` 可设置通用寄存器、`eflags`、`fs_base`、`gs_base`。
模拟器加载 PT_LOAD 段并处理 RELATIVE 重定位，提供简化入口栈和有限的
read/write/exit/exit_group/brk/arch_prctl 系统调用。其他系统调用会报告编号并停止。
模拟器没有动态链接器、完整 Linux ABI、文件/网络系统调用或共享库解析；
动态 ELF 仅允许显式指定局部 `entry`，外部依赖须自行初始化。完整程序优先用 QEMU。

## GDB

```json
{"path":"chall","commands":"break main\ncontinue\ninfo registers\nx/12i $pc\nstepi","timeout":30}
```

每次调用创建独立 QEMU 与 GDB，使用私有 Unix socket；可并发，不共享 1234 端口。
命令执行结束或超时后清理会话。它是一次调用内的多命令调试，不跨 MCP 调用保持交互状态。
若需人工长期交互，可在容器终端自行启动 `qemu-x86_64 -L /usr/x86_64-linux-gnu -g 1234 ./chall`，
再通过 `gdb-multiarch ./chall` 的 `target remote :1234` 连接；该手工方式需自行选择空闲端口。

## 验证

`tests/binary/Dockerfile` 只在测试镜像中加入交叉汇编器。测试使用本地生成的 ELF，
覆盖真实 guest libc、argv/stdin、超时、1600 万元素 NumPy、Unicorn PIE/函数/断点/错误、并发 GDB。
构建与运行命令见[容器内回归](development.md#容器内回归)。

参考：[QEMU user-mode](https://www.qemu.org/docs/master/user/main.html)、
[Unicorn API](https://github.com/unicorn-engine/unicorn/blob/master/include/unicorn/unicorn.h)。
