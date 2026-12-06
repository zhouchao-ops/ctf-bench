"""Readiness must include wrappers, not just their Python interpreter."""

from pathlib import Path

from server.models import ToolSpec
from server.registry import Registry, digest
from server.tool_readiness import readiness


def spec(**kwargs):
    return ToolSpec(name="check", title="检查", description="检查", **kwargs)


def test_python_wrapper_without_binary_or_script_is_unavailable(monkeypatch):
    monkeypatch.setattr("server.tool_readiness.missing", lambda _: [])
    monkeypatch.setattr(
        "server.tool_readiness.shutil.which",
        lambda cmd: "/usr/bin/python3" if cmd == "python3" else None,
    )
    monkeypatch.setattr(Path, "is_file", lambda _: False)
    tool = spec(command="python3", args=["/app/tools/john.py"])
    before = digest(tool.model_dump())
    result = readiness(tool)
    assert not result["available"]
    assert "缺少程序：john" in result["unavailable_reasons"]
    assert "缺少脚本：/app/tools/john.py" in result["unavailable_reasons"]
    assert digest(tool.model_dump()) == before


def test_complete_wrapper_and_missing_system_module(monkeypatch):
    monkeypatch.setattr("server.tool_readiness.missing", lambda _: [])
    monkeypatch.setattr("server.tool_readiness.shutil.which", lambda cmd: cmd)
    monkeypatch.setattr(Path, "is_file", lambda _: True)
    monkeypatch.setattr("server.tool_readiness.missing_modules", lambda modules: ["pwn"])
    result = readiness(spec(command="/usr/bin/env", args=["/app/tools/checksec_report.py"]))
    assert not result["available"]
    assert result["unavailable_reasons"] == ["缺少系统 Python 模块：pwn"]
    monkeypatch.setattr("server.tool_readiness.missing_modules", lambda _: [])
    assert readiness(spec(command="/usr/bin/env", args=["/app/tools/checksec_report.py"]))[
        "available"
    ]


def test_declared_package_and_dictionary_are_checked(monkeypatch):
    monkeypatch.setattr("server.tool_readiness.missing", lambda _: ["wordlists"])
    monkeypatch.setattr("server.tool_readiness.shutil.which", lambda cmd: cmd)
    monkeypatch.setattr(Path, "is_file", lambda _: False)
    tool = spec(
        command="john",
        input_schema={
            "type": "object",
            "properties": {"wordlist": {"type": "string", "default": "/usr/share/test.txt"}},
            "additionalProperties": False,
        },
    )
    result = readiness(tool)
    assert not result["available"]
    assert result["missing_dependencies"] == ["wordlists"]
    assert "缺少默认字典：/usr/share/test.txt" in result["unavailable_reasons"]


def test_inspection_does_not_run_arbitrary_scripts(tmp_path, monkeypatch):
    monkeypatch.setattr("server.tool_readiness.missing", lambda _: [])
    monkeypatch.setattr("server.tool_readiness.shutil.which", lambda cmd: cmd)
    marker = tmp_path / "must-not-exist"
    tool = spec(command="python3", script=f"open({str(marker)!r}, 'w').write('bad')")
    registry = Registry(tmp_path / "unused", tmp_path)
    registry.tools = {tool.name: tool}
    assert registry.describe()[0]["available"]
    assert not marker.exists()


def test_boot_gate_fails_on_missing_bundled_dependency(monkeypatch):
    from scripts import check_tools

    monkeypatch.setattr(check_tools.Registry, "parse", lambda _: [spec(command="absent")])
    monkeypatch.setattr("server.tool_readiness.missing", lambda _: [])
    monkeypatch.setattr("server.tool_readiness.shutil.which", lambda _: None)
    assert check_tools.main()
