"""Bounded x86-64 ELF / function emulation. Not a Linux dynamic linker."""

import base64
import json
import shlex
import struct
import sys
import time
from collections import deque

import unicorn as uc
from bin_run import resolve_target, stdin_bytes
from elftools.elf.elffile import ELFFile
from unicorn import x86_const as x86

PAGE = 4096
STACK = 0x7FFFFF000000
STACK_SIZE = 2 * 1024 * 1024
MASK = (1 << 64) - 1
REGS = {
    name: getattr(x86, "UC_X86_REG_" + name.upper())
    for name in (
        "rax",
        "rbx",
        "rcx",
        "rdx",
        "rsi",
        "rdi",
        "rbp",
        "rsp",
        "rip",
        "r8",
        "r9",
        "r10",
        "r11",
        "r12",
        "r13",
        "r14",
        "r15",
        "eflags",
        "fs_base",
        "gs_base",
    )
}


def number(value):
    return int(value, 0) if isinstance(value, str) else int(value)


def address(value):
    value = number(value)
    if not 0 <= value < (1 << 47):
        raise ValueError("地址必须是低半区 x86-64 用户地址")
    return value


def structured(value, kind):
    result = json.loads(value) if isinstance(value, str) else value
    if not isinstance(result, kind):
        raise ValueError("JSON 参数类型不匹配")
    return result


class Emulator:
    def __init__(self, values):
        self.values = values
        self.machine = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_64)
        self.pages = {}
        self.limit = int(values.get("max_instructions", 100000))
        self.timeout = float(values.get("timeout", 10))
        trace_limit = int(values.get("trace_limit", 32))
        if not 1 <= self.limit <= 5000000 or not 0 < self.timeout <= 120:
            raise ValueError("步数范围 1..5000000，timeout 范围 (0,120]")
        if not 0 <= trace_limit <= 2000:
            raise ValueError("trace_limit 范围 0..2000")
        self.trace = deque(maxlen=trace_limit)
        self.count = 0
        self.reason = None
        self.detail = None
        self.exit_code = None
        self.stdout, self.stderr = bytearray(), bytearray()
        self.truncated = False
        self.input = stdin_bytes(values)
        self.input_offset = 0
        self.breakpoints = {
            address(s.strip()) for s in values.get("breakpoints", "").split(",") if s.strip()
        }
        self.until = address(values["until"]) if values.get("until") else None
        self.warnings = []
        self.load()

    def map(self, start, size, perms=3, merge=False):
        start, end = start & -PAGE, (start + size + PAGE - 1) & -PAGE
        if size < 0 or end > 1 << 47 or end < start or end - start > 128 * 1024 * 1024:
            raise ValueError("映射范围无效或超过 128 MiB")
        new = [p for p in range(start, end, PAGE) if p not in self.pages]
        if (len(self.pages) + len(new)) * PAGE > 128 * 1024 * 1024:
            raise ValueError("总映射超过 128 MiB")
        if not merge and len(new) != (end - start) // PAGE:
            raise ValueError("内存映射与已有区间重叠")
        for page in range(start, end, PAGE):
            if page not in self.pages:
                self.machine.mem_map(page, PAGE, perms)
                self.pages[page] = perms
            elif merge:
                self.pages[page] |= perms
                self.machine.mem_protect(page, PAGE, self.pages[page])

    def load(self):
        path = resolve_target(self.values["path"])
        if path.stat().st_size > 128 * 1024 * 1024:
            raise ValueError("ELF 文件不能超过 128 MiB")
        with path.open("rb") as source:
            elf = ELFFile(source)
            if elf.elfclass != 64 or not elf.little_endian or elf["e_machine"] != "EM_X86_64":
                raise ValueError("仅支持 little-endian x86-64 ELF")
            if elf["e_type"] not in {"ET_EXEC", "ET_DYN"}:
                raise ValueError("需要 ET_EXEC 或 ET_DYN ELF")
            self.base = (
                address(self.values.get("load_base", "0x400000"))
                if elf["e_type"] == "ET_DYN"
                else 0
            )
            if self.base % PAGE:
                raise ValueError("load_base 必须按 4096 字节对齐")
            segments = list(elf.iter_segments())
            dynamic = any(s["p_type"] == "PT_INTERP" for s in segments)
            if dynamic and not self.values.get("entry"):
                raise ValueError(
                    "动态链接 ELF 请使用 bin_run 的 QEMU；局部模拟须显式指定 entry，"
                    "并自行提供外部函数依赖"
                )
            if dynamic:
                self.warnings.append("未加载动态解释器或共享库；仅执行指定的局部代码")
            loads = [s for s in segments if s["p_type"] == "PT_LOAD" and s["p_memsz"]]
            if not loads:
                raise ValueError("ELF 没有可加载段")
            for segment in loads:
                if (
                    segment["p_filesz"] > segment["p_memsz"]
                    or segment["p_offset"] + segment["p_filesz"] > path.stat().st_size
                ):
                    raise ValueError("ELF 段大小无效")
                start = self.base + segment["p_vaddr"]
                flags = segment["p_flags"]
                perms = (1 if flags & 4 else 0) | (2 if flags & 2 else 0) | (4 if flags & 1 else 0)
                self.map(start, segment["p_memsz"], perms, merge=True)
            for segment in loads:
                self.machine.mem_write(self.base + segment["p_vaddr"], segment.data())
            unresolved = 0
            for section in elf.iter_sections():
                if section["sh_type"] != "SHT_RELA":
                    continue
                for relocation in section.iter_relocations():
                    if relocation["r_info_type"] == 8 and relocation["r_info_sym"] == 0:
                        self.machine.mem_write(
                            self.base + relocation["r_offset"],
                            struct.pack("<Q", (self.base + relocation["r_addend"]) & MASK),
                        )
                    elif relocation["r_info_type"] != 0:
                        unresolved += 1
            if unresolved:
                if not self.values.get("entry"):
                    raise ValueError(f"存在 {unresolved} 个不支持的重定位；完整运行请使用 QEMU")
                self.warnings.append(f"{unresolved} 个外部/非 RELATIVE 重定位未解析")
            self.entry = (
                address(self.values["entry"])
                if self.values.get("entry")
                else self.base + elf["e_entry"]
            )
            self.heap = (
                max(self.base + s["p_vaddr"] + s["p_memsz"] for s in loads) + PAGE - 1
            ) & -PAGE
        self.map(STACK, STACK_SIZE)
        self.brk_start = self.brk_current = self.heap
        self.return_address = None
        mode = self.values.get("mode", "process")
        if mode not in {"process", "function"}:
            raise ValueError("mode 必须为 process 或 function")
        top = STACK + STACK_SIZE - 16
        pointers = []
        for value in reversed([str(path), *shlex.split(self.values.get("arguments", ""))]):
            data = value.encode() + b"\0"
            top -= len(data)
            if top < STACK + PAGE:
                raise ValueError("argv 超过栈容量")
            self.machine.mem_write(top, data)
            pointers.insert(0, top)
        # Linux entry layout: argc, argv, NULL, empty envp, minimal auxv terminator.
        words = [len(pointers), *pointers, 0, 0, 6, PAGE, 9, self.entry, 0, 0]
        top = (top - 8 * len(words)) & -16
        self.machine.mem_write(top, struct.pack("<" + "Q" * len(words), *words))
        if mode == "function":
            self.return_address = STACK - PAGE
            self.map(self.return_address, PAGE, 5)
            top = STACK + STACK_SIZE - 8
            self.machine.mem_write(top, struct.pack("<Q", self.return_address))
        self.machine.reg_write(REGS["rsp"], top)
        for block in structured(self.values.get("memory", "[]"), list):
            start = address(block["address"])
            data = bytes.fromhex(block.get("hex", ""))
            size = number(block.get("size", len(data)))
            if len(data) > size or size <= 0:
                raise ValueError("memory.size 必须为正且容纳 hex 数据")
            if block.get("map", False):
                self.map(start, size)
            self.machine.mem_write(start, data)
        for name, value in structured(self.values.get("registers", "{}"), dict).items():
            if name not in REGS or name == "rip":
                raise ValueError(f"未知寄存器 {name}；起始 RIP 使用 entry")
            self.machine.reg_write(REGS[name], number(value) & MASK)
        self.machine.hook_add(uc.UC_HOOK_CODE, self.step)
        self.machine.hook_add(uc.UC_HOOK_INSN, self.syscall, None, 1, 0, x86.UC_X86_INS_SYSCALL)

    def stop(self, reason, detail=None):
        self.reason, self.detail = reason, detail
        self.machine.emu_stop()

    def step(self, machine, pc, size, _):
        if pc == self.return_address:
            self.stop("return")
            return
        if pc in self.breakpoints or pc == self.until:
            self.stop("breakpoint" if pc in self.breakpoints else "until")
            return
        if self.count >= self.limit:
            self.stop("instruction_limit")
            return
        self.count += 1
        if self.trace.maxlen:
            self.trace.append({"address": hex(pc), "hex": bytes(machine.mem_read(pc, size)).hex()})

    def syscall(self, machine, _):
        nr = machine.reg_read(REGS["rax"])
        a, b, c = [machine.reg_read(REGS[r]) for r in ("rdi", "rsi", "rdx")]
        try:
            if nr in {60, 231}:
                self.exit_code = a & 255
                self.stop("exit")
                return
            if nr == 0 and a == 0:
                data = self.input[self.input_offset : self.input_offset + min(c, 65536)]
                if data:
                    machine.mem_write(b, data)
                self.input_offset += len(data)
                result = len(data)
            elif nr == 1 and a in {1, 2}:
                if c > 1024 * 1024:
                    self.stop("io_limit", "单次 write 超过 1 MiB")
                    return
                data = bytes(machine.mem_read(b, c)) if c else b""
                output = self.stdout if a == 1 else self.stderr
                remaining = max(0, 65536 - len(output))
                output.extend(data[:remaining])
                self.truncated |= len(data) > remaining
                result = c
            elif nr in {0, 1}:
                result = -9  # EBADF: only the virtual stdin/stdout/stderr exist.
            elif nr == 12:
                if a >= self.brk_start:
                    if a > self.heap:
                        new = (a + PAGE - 1) & -PAGE
                        self.map(self.heap, new - self.heap)
                        self.heap = new
                    self.brk_current = a
                result = self.brk_current
            elif nr == 158 and a in {0x1001, 0x1002}:
                machine.reg_write(REGS["fs_base" if a == 0x1002 else "gs_base"], b)
                result = 0
            else:
                self.stop(
                    "unsupported_syscall", {"number": nr, "arguments": [hex(a), hex(b), hex(c)]}
                )
                return
            machine.reg_write(REGS["rax"], result & MASK)
            machine.reg_write(REGS["rcx"], machine.reg_read(REGS["rip"]) + 2)
            machine.reg_write(REGS["r11"], machine.reg_read(REGS["eflags"]))
        except (uc.UcError, ValueError) as exc:
            self.stop("memory_fault", str(exc))

    def execute(self):
        started = time.monotonic()
        try:
            self.machine.emu_start(self.entry, 0, timeout=int(self.timeout * 1000000))
        except uc.UcError as exc:
            self.reason, self.detail = "emulation_error", str(exc)
        if self.reason is None:
            self.reason = "timeout" if self.machine.query(uc.UC_QUERY_TIMEOUT) else "stopped"
        inspection = []
        total = 0
        for block in structured(self.values.get("inspect", "[]"), list):
            start, size = address(block["address"]), number(block["size"])
            total += size
            if size < 0 or total > 65536:
                raise ValueError("内存读取总量不能超过 65536 字节")
            try:
                inspection.append(
                    {"address": hex(start), "hex": bytes(self.machine.mem_read(start, size)).hex()}
                )
            except uc.UcError as exc:
                inspection.append({"address": hex(start), "error": str(exc)})
        return {
            "stop_reason": self.reason,
            "detail": self.detail,
            "exit_code": self.exit_code,
            "entry": hex(self.entry),
            "load_base": hex(self.base),
            "instructions": self.count,
            "duration_ms": round((time.monotonic() - started) * 1000),
            "registers": {name: hex(self.machine.reg_read(reg)) for name, reg in REGS.items()},
            "stdout": self.stdout.decode(errors="replace"),
            "stderr": self.stderr.decode(errors="replace"),
            "stdout_base64": base64.b64encode(self.stdout).decode(),
            "stderr_base64": base64.b64encode(self.stderr).decode(),
            "output_truncated": self.truncated,
            "trace": list(self.trace),
            "memory": inspection,
            "warnings": self.warnings,
        }


def main():
    try:
        result = Emulator(json.load(sys.stdin)).execute()
        print(json.dumps(result, ensure_ascii=False), flush=True)
        return (
            0
            if result["stop_reason"]
            in {"exit", "return", "breakpoint", "until", "instruction_limit"}
            else 1
        )
    except Exception as exc:
        print(json.dumps({"stop_reason": "setup_error", "detail": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
