"""Declarative Kali packages and cached inspection; never install from the API process."""

import os
import re
import shutil
import subprocess
from functools import lru_cache

from pydantic import BaseModel, ConfigDict, Field, field_validator

from server.apt_packages import package_inventory

APT_PACKAGE = r"^[a-z0-9][a-z0-9+.-]{0,100}(?:=[A-Za-z0-9.+:~_-]{1,120})?$"


class Dependencies(BaseModel):
    model_config = ConfigDict(extra="forbid")
    apt: list[str] = Field(default_factory=list, max_length=40)

    @field_validator("apt")
    @classmethod
    def packages(cls, values):
        if any(not re.fullmatch(APT_PACKAGE, item) for item in values):
            raise ValueError("APT 依赖只接受包名或 包名=版本，不能包含命令、URL 或安装选项")
        if len({item.split("=", 1)[0] for item in values}) != len(values):
            raise ValueError("依赖包不能重复")
        return sorted(values)


@lru_cache(maxsize=1)
def package_state():
    if not shutil.which("dpkg-query"):
        return {}, {}
    try:
        return package_inventory()
    except (OSError, subprocess.SubprocessError):
        return {}, {}


def installed_packages():
    return package_state()[0]


def missing(dependencies):
    installed = installed_packages()
    providers = package_state()[1]
    absent = []
    for item in dependencies.apt:
        name, _, version = item.partition("=")
        versions = ([installed[name]] if name in installed else []) + [
            v for _, v in providers.get(name, [])
        ]
        if not versions or (version and version not in versions):
            absent.append(item)
    return absent


@lru_cache(maxsize=1)
def commands():
    found = {}
    for directory in os.get_exec_path():
        try:
            for entry in os.scandir(directory):
                if entry.name not in found and entry.is_file() and os.access(entry.path, os.X_OK):
                    found[entry.name] = entry.path
        except OSError:
            continue
    return found


def inventory(query="", limit=50):
    words = query.lower().split()

    def matches(name):
        return not words or any(word in name.lower() for word in words)

    binaries = [
        {"name": name, "path": path} for name, path in sorted(commands().items()) if matches(name)
    ]
    packages = [
        {"name": name, "version": version}
        for name, version in sorted(installed_packages().items())
        if matches(name)
    ]
    return {
        "commands": binaries[:limit],
        "packages": packages[:limit],
        "command_count": len(binaries),
        "package_count": len(packages),
    }
