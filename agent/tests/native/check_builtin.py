"""Run inside an isolated full-tool container; only local fixtures and version commands."""

import functools
import http.server
import json
import os
import struct
import subprocess
import tempfile
import threading
import urllib.request
from pathlib import Path


def run(argv, payload=None, codes=(0,)):
    result = subprocess.run(
        argv,
        input=payload,
        text=True,
        capture_output=True,
        timeout=45,
        env={**os.environ, "TERM": "dumb"},
    )
    assert result.returncode in codes, (argv, result.returncode, result.stderr[-1500:])
    print("PASS", argv[0], " ".join(argv[1:3]), flush=True)
    return result.stdout


versions = [
    ["dig", "-v"],
    ["whois", "--version"],
    ["nmap", "--version"],
    ["gobuster", "--version"],
    ["whatweb", "--version"],
    ["ffuf", "-V"],
    ["sqlmap", "--version"],
    ["nikto", "-Version"],
    ["john", "--list=build-info"],
    ["file", "--version"],
    ["strings", "--version"],
    ["readelf", "--version"],
    ["objdump", "--version"],
    ["radare2", "-v"],
    ["gdb", "--version"],
    ["binwalk", "--help"],
    ["ROPgadget", "--version"],
    ["gdb-multiarch", "--version"],
    ["qemu-x86_64", "--version"],
    ["redis-cli", "--version"],
    ["mariadb", "--version"],
]
for argv in versions:
    run(argv)
run(["hydra", "-h"], codes=(0, 255))
run(["/usr/bin/python3", "-c", "import pwn,numpy,unicorn,elftools,capstone; print('imports OK')"])

with tempfile.TemporaryDirectory(prefix="qiming-tools-check-") as directory:
    root = Path(directory)
    # Minimal static x86-64 ELF: exit(0), no network or filesystem operations.
    code = bytes.fromhex("b83c00000031ff0f05")
    ident = b"\x7fELF\x02\x01\x01" + b"\0" * 9
    elf = struct.pack("<16sHHIQQQIHHHHHH", ident, 2, 62, 1, 0x400078, 64, 0, 0, 64, 56, 1, 64, 0, 0)
    elf += struct.pack(
        "<IIQQQQQQ", 1, 5, 0, 0x400000, 0x400000, 120 + len(code), 120 + len(code), 4096
    )
    target = root / "exit-zero"
    target.write_bytes(elf + code)
    target.chmod(0o700)
    (root / "check.txt").write_text("QIMING-TOOLS-OK")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=directory)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        calls = {
            "http_request": {"url": f"http://127.0.0.1:{httpd.server_port}/check.txt"},
            "file_type": {"path": str(target)},
            "strings_extract": {"path": str(root / "check.txt")},
            "elf_view": {"path": str(target), "view": "header"},
            "disassemble": {"path": "/bin/true", "engine": "objdump"},
            "checksec": {"path": str(target)},
            "binwalk_scan": {"path": str(target)},
            "r2_functions": {"path": "/bin/true"},
            "bin_run": {"path": str(target), "engine": "qemu_x86_64"},
            "python_run": {"code": "import numpy; print(numpy.arange(3).sum())"},
            "unicorn_elf_run": {"path": str(target)},
            "gdb_x86_64": {"path": str(target), "commands": "info registers\ncontinue"},
            "workspace_list": {},
        }
        for name, arguments in calls.items():
            request = urllib.request.Request(
                f"http://127.0.0.1:8765/api/tools/{name}/run",
                data=json.dumps({"arguments": arguments}).encode(),
                headers={"Content-Type": "application/json", "X-Task-Id": "native-check"},
            )
            with urllib.request.urlopen(request, timeout=60) as response:
                result = json.load(response)
            assert result["status"] == "success", (name, result)
            if name == "http_request":
                assert "QIMING-TOOLS-OK" in result["stdout"]
            if name == "python_run":
                assert result["stdout"].strip() == "3"
            if name == "unicorn_elf_run":
                assert json.loads(result["stdout"])["stop_reason"] == "exit"
            print("PASS API", name, flush=True)
    finally:
        httpd.shutdown()
        httpd.server_close()
print("Native tool validation complete; no competition or external target was contacted.")
