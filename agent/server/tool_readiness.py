"""Read-only checks for tool executables and bundled helper dependencies.

Keep installation metadata separate from immutable tool revisions and Skills.
These checks report readiness; they never execute a user-defined tool or script.
"""

import json
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

from server.dependencies import missing

HELPERS = {
    "/app/tools/john.py": (["john"], []),
    "/app/tools/elf_view.py": (["readelf"], []),
    "/app/tools/disassemble.py": (["objdump", "radare2", "gdb"], []),
    "/app/tools/checksec_report.py": ([], ["pwn"]),
    "/app/tools/python_run.py": ([], ["numpy"]),
    "/app/tools/unicorn_elf.py": ([], ["unicorn", "elftools"]),
    "/app/tools/gdb_run.py": (["gdb-multiarch"], []),
}


@lru_cache(maxsize=32)
def missing_modules(modules):
    """Only probe fixed, bundled module names using the tools' system Python."""
    try:
        result = subprocess.run(
            [
                "/usr/bin/python3",
                "-c",
                "import importlib.util,json,sys; "
                "print(json.dumps([m for m in sys.argv[1:] "
                "if importlib.util.find_spec(m) is None]))",
                *modules,
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return list(modules)


def readiness(spec):
    absent = missing(spec.dependencies)
    reasons = [f"缺少软件包：{name}" for name in absent]
    commands = [spec.command]
    for arg in spec.args:
        if not isinstance(arg, str) or not arg.startswith("/app/tools/") or "{{" in arg:
            continue
        if not Path(arg).is_file():
            reasons.append(f"缺少脚本：{arg}")
        binaries, modules = HELPERS.get(arg, ([], []))
        commands.extend(binaries)
        if modules:
            reasons.extend(f"缺少系统 Python 模块：{m}" for m in missing_modules(tuple(modules)))
        if arg in {"/app/tools/bin_run.py", "/app/tools/gdb_run.py"}:
            if not (shutil.which("qemu-x86_64") or shutil.which("qemu-x86_64-static")):
                reasons.append("缺少程序：qemu-x86_64")
    for command in dict.fromkeys(commands):
        if shutil.which(command) is None:
            reasons.append(f"缺少程序：{command}")
    # Only inspect bundled default dictionaries, never user-supplied paths or targets.
    wordlist = spec.input_schema.get("properties", {}).get("wordlist", {}).get("default")
    if isinstance(wordlist, str) and wordlist.startswith("/usr/share/"):
        if not Path(wordlist).is_file():
            reasons.append(f"缺少默认字典：{wordlist}")
    return {
        "available": not reasons,
        "missing_dependencies": absent,
        "unavailable_reasons": reasons,
    }
