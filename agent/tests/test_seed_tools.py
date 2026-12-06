"""种子工具定义的约束：占位符必须有对应参数，且默认值足以拼出完整命令。"""

import re
from pathlib import Path

import pytest

from server.models import ToolSpec
from server.registry import Registry

ROOT = Path(__file__).parents[1]
SEED = ROOT / "config/tools.yaml"


def specs():
    return Registry.parse(SEED.read_text())


def test_seed_parses():
    tools = specs()
    assert len(tools) >= 20
    assert len({tool.name for tool in tools}) == len(tools)


@pytest.mark.parametrize("spec", specs(), ids=lambda spec: spec.name)
def test_defaults_build_complete_argv(spec):
    argv = Registry.argv(spec, Registry.arguments(spec, {}))
    assert argv[0] == spec.command
    assert not [arg for arg in argv if "{{" in arg]


@pytest.mark.parametrize("spec", specs(), ids=lambda spec: spec.name)
def test_referenced_helpers_are_shipped(spec):
    for arg in spec.args:
        if arg.startswith("/app/"):
            assert (ROOT / arg.removeprefix("/app/")).exists(), arg


def test_timeout_cap_allows_long_scans():
    spec = {"name": "long", "title": "长任务", "description": "测试", "command": "true"}
    assert ToolSpec(**spec, timeout=1800).timeout == 1800
    with pytest.raises(ValueError):
        ToolSpec(**spec, timeout=3601)


def pattern(name: str, prop: str) -> str:
    spec = next(spec for spec in specs() if spec.name == name)
    return spec.input_schema["properties"][prop]["pattern"]


def test_file_path_pattern():
    accept = ["chall", "./chall", "/bin/ls", "/workspace/a-b.bin", "dir/pwn"]
    reject = ["-o", "/-x", "a b", "a;b", "a|b", "a$b"]
    for name in ("file_type", "bin_run", "elf_view", "checksec", "john_crack"):
        regex = pattern(name, "file" if name == "john_crack" else "path")
        for value in accept:
            assert re.fullmatch(regex, value), f"{name} 拒绝了 {value}"
        for value in reject:
            assert not re.fullmatch(regex, value), f"{name} 接受了 {value}"


def test_scanner_target_pattern_rejects_option_injection():
    regex = pattern("nmap_port_scan", "target")
    assert re.fullmatch(regex, "10.0.0.0/24")
    assert re.fullmatch(regex, "example.com")
    for value in ("-sS", "--script=x", "a b", "a;rm -rf /"):
        assert not re.fullmatch(regex, value), value
