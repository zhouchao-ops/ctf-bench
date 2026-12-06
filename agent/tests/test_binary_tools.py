import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from server.apt_packages import package_inventory
from server.dependencies import Dependencies, missing
from server.registry import Registry


def test_virtual_package_provides(monkeypatch):
    output = (
        "qemu-user-binfmt\t1:11\tinstalled\tqemu-user-static\n"
        "real\t4.2\tinstalled\tvirtual (= 4.2), extra\n"
        "removed\t1\tnot-installed\tghost\n"
    )
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout=output))
    actual, providers = package_inventory()
    assert "removed" not in actual and "ghost" not in providers
    assert providers["qemu-user-static"] == [("qemu-user-binfmt", None)]
    monkeypatch.setattr("server.dependencies.installed_packages", lambda: actual)
    monkeypatch.setattr("server.dependencies.package_state", lambda: (actual, providers))
    assert missing(Dependencies(apt=["qemu-user-static", "virtual=4.2"])) == []
    assert missing(Dependencies(apt=["virtual=5", "qemu-user-static=1"])) == [
        "qemu-user-static=1",
        "virtual=5",
    ]


def test_binary_tools_optional_defaults_and_timeouts():
    tools = {s.name: s for s in Registry.parse(Path("config/binary-tools.yaml").read_text())}
    assert len(tools) == 4
    for name in ("bin_run", "unicorn_elf_run", "gdb_x86_64"):
        spec = tools[name]
        assert spec.input_schema["required"] == ["path"]
        assert spec.workspace_mode == "task"
        assert spec.input_mode == "json_stdin"
        assert Registry.arguments(spec, {"path": "chall"})["stdin"] == ""
    assert tools["python_run"].input_schema["properties"]["timeout"]["maximum"] == 1800
    assert tools["python_run"].timeout > 1800


def test_bin_command_and_input(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path("tools").resolve()))
    import bin_run

    target = tmp_path / "guest"
    target.write_bytes(b"\x7fELF\x02\x01" + b"\0" * 12 + b"\x3e\x00")
    monkeypatch.setattr(bin_run.platform, "machine", lambda: "aarch64")
    monkeypatch.setattr(bin_run.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setenv("TOOLBOX_INPUT_DIR", str(tmp_path))
    argv = bin_run.command("guest", '"two words" ";"', sysroot=str(tmp_path))
    assert argv == ["/usr/bin/qemu-x86_64", "-L", str(tmp_path), str(target), "two words", ";"]
    assert bin_run.stdin_bytes({"stdin": "00ff61", "stdin_encoding": "hex"}) == b"\0\xffa"
    assert bin_run.stdin_bytes({"stdin": "a\\nb", "stdin_encoding": "text"}) == b"a\\nb"
    with pytest.raises(ValueError):
        bin_run.stdin_bytes({"stdin": "!", "stdin_encoding": "base64"})


def test_partial_output_survives_timeout():
    result = subprocess.run(
        [
            sys.executable,
            "tools/bin_run.py",
            "--path",
            sys.executable,
            "--arguments",
            '-u -c "import time; print(123, flush=True); time.sleep(3)"',
            "--timeout",
            ".1",
        ],
        capture_output=True,
        text=True,
        timeout=3,
    )
    assert result.returncode == 124
    assert result.stdout == "123\n" and "已保留输出" in result.stderr
