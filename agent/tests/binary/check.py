"""Benign, offline functional checks using generated ELF fixtures only."""

import concurrent.futures
import json
import struct
import subprocess
import tempfile
from pathlib import Path

BASE = 0x400000


def elf(path, code, dynamic=False, flags=7):
    data = bytearray(0x1000)
    ident = b"\x7fELF\x02\x01\x01" + b"\0" * 9
    data[:64] = struct.pack(
        "<16sHHIQQQIHHHHHH",
        ident,
        3 if dynamic else 2,
        62,
        1,
        (0 if dynamic else BASE) + 0x1000,
        64,
        0,
        0,
        64,
        56,
        1,
        0,
        0,
        0,
    )
    data[64:120] = struct.pack(
        "<IIQQQQQQ",
        1,
        flags,
        0,
        0 if dynamic else BASE,
        0,
        len(data) + len(code),
        len(data) + len(code) + 4096,
        4096,
    )
    data.extend(code)
    path.write_bytes(data)
    path.chmod(0o700)
    return str(path)


def call(helper, values, expected=0):
    result = subprocess.run(
        ["/usr/bin/python3", "/app/tools/" + helper + ".py"],
        input=json.dumps(values),
        text=True,
        errors="replace",
        capture_output=True,
        timeout=40,
    )
    assert result.returncode == expected, (helper, result.returncode, result.stdout, result.stderr)
    return result


with tempfile.TemporaryDirectory(prefix="binary-check-") as directory:
    root = Path(directory)
    # Read stdin to stack then write it out and exit.
    echo = bytes.fromhex(
        "4883ec2031c031ff4889e6ba200000000f054889c2b801000000bf010000000f05b83c00000031ff0f05"
    )
    path = elf(root / "echo", echo)
    assert (
        call("bin_run", {"path": path, "stdin": "native\\n", "engine": "qemu_x86_64"}).stdout
        == "native\n"
    )
    assert (
        call(
            "bin_run", {"path": path, "stdin": "0061ff", "stdin_encoding": "hex", "engine": "auto"}
        ).stdout
        == "\0a�"
    )
    result = json.loads(call("unicorn_elf", {"path": path, "stdin": "hello\\n"}).stdout)
    assert (
        result["stdout"] == "hello\n"
        and result["stop_reason"] == "exit"
        and result["exit_code"] == 0
    ), result
    assert result["instructions"] > 0 and result["trace"]
    # PIE load offset and automatic entry resolution.
    pie = elf(root / "pie", echo, dynamic=True)
    result = json.loads(
        call("unicorn_elf", {"path": pie, "load_base": "0x600000", "stdin": "PIE"}).stdout
    )
    assert result["stdout"] == "PIE" and result["entry"] == "0x601000", result
    # SysV function arguments and return sentinel.
    function = elf(root / "function", bytes.fromhex("488d0437c3"))
    result = json.loads(
        call(
            "unicorn_elf",
            {"path": function, "mode": "function", "registers": '{"rdi": 20, "rsi": 22}'},
        ).stdout
    )
    assert result["stop_reason"] == "return" and result["registers"]["rax"] == "0x2a", result
    result = json.loads(call("unicorn_elf", {"path": function, "breakpoints": "0x401000"}).stdout)
    assert result["stop_reason"] == "breakpoint" and result["instructions"] == 0
    brk = elf(root / "brk", bytes.fromhex("b80c00000031ff0f05488d7801b80c0000000f05ebfe"))
    result = json.loads(call("unicorn_elf", {"path": brk, "max_instructions": 7}).stdout)
    assert int(result["registers"]["rax"], 16) % 4096 == 1, result
    result = json.loads(
        call(
            "unicorn_elf",
            {
                "path": function,
                "mode": "function",
                "registers": '{"rdi":20,"rsi":22}',
                "memory": '[{"address":"0x600000","size":4096,"map":true,"hex":"414200"}]',
                "inspect": '[{"address":"0x600000","size":4}]',
            },
        ).stdout
    )
    assert result["memory"][0]["hex"] == "41420000", result
    loop = elf(root / "loop", bytes.fromhex("ebfe"))
    result = json.loads(
        call("unicorn_elf", {"path": loop, "max_instructions": 23, "trace_limit": 3}).stdout
    )
    assert (
        result["stop_reason"] == "instruction_limit"
        and result["instructions"] == 23
        and len(result["trace"]) == 3
    ), result
    call("bin_run", {"path": loop, "timeout": 0.1}, 124)
    unsupported = elf(root / "unsupported", bytes.fromhex("b8290000000f05"))
    result = json.loads(call("unicorn_elf", {"path": unsupported}, 1).stdout)
    assert result["stop_reason"] == "unsupported_syscall" and result["detail"]["number"] == 41, (
        result
    )
    fault = elf(root / "fault", bytes.fromhex("4831c0488b00"))
    result = json.loads(call("unicorn_elf", {"path": fault}, 1).stdout)
    assert result["stop_reason"] == "emulation_error", result
    result = call(
        "python_run",
        {
            "code": (
                "import numpy as np; a=np.arange(16000000,dtype=np.uint32); "
                "print(int(np.count_nonzero((a & 127)==65)))"
            ),
            "timeout": 10,
        },
    )
    assert result.stdout == "125000\n", result.stdout
    # Link against the guest libc; absence of the sysroot reproduces the reported loader failure.
    subprocess.run(
        ["x86_64-linux-gnu-as", "-o", str(root / "dynamic.o"), "/checks/dynamic.s"], check=True
    )
    subprocess.run(
        [
            "x86_64-linux-gnu-ld",
            "-o",
            str(root / "dynamic"),
            str(root / "dynamic.o"),
            "--dynamic-linker=/lib64/ld-linux-x86-64.so.2",
            "-L/usr/x86_64-linux-gnu/lib",
            "-l:libc.so.6",
        ],
        check=True,
    )
    dynamic = str(root / "dynamic")
    result = call(
        "bin_run", {"path": dynamic, "arguments": '"argument with spaces"', "stdin": "input\\n"}
    )
    assert "argument with spaces\n" in result.stdout and "input\n" in result.stdout, result.stdout
    result = json.loads(call("unicorn_elf", {"path": dynamic}, 2).stdout)
    assert "QEMU" in result["detail"]

    # Concurrent debug sessions must not race for a global TCP port.
    def debug(_):
        return call(
            "gdb_run",
            {
                "path": path,
                "commands": (
                    "break *0x401004\ncontinue\ninfo registers rip\nstepi\ninfo registers rsp"
                ),
            },
        ).stdout

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for output in pool.map(debug, range(2)):
            assert "0x401004" in output and "rsp" in output, output
    print(
        "PASS: QEMU dynamic libc / argv / stdin / timeout; 16M NumPy batch; "
        "Unicorn static / PIE / function / breakpoints / bounds / faults; concurrent GDB"
    )
