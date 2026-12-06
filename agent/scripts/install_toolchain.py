#!/usr/bin/env python3
"""Build-time installation of validated repository packages (stdlib only)."""

import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from server.apt_packages import package_inventory  # noqa: E402

PATTERN = r"^[a-z0-9][a-z0-9+.-]{0,100}(?:=[A-Za-z0-9.+:~_-]{1,120})?$"


def install(path):
    data = json.loads(Path(path).read_text())
    packages = data.get("apt", [])
    if set(data) != {"apt"} or not isinstance(packages, list) or len(packages) > 200:
        raise ValueError("Invalid package manifest")
    if any(not isinstance(p, str) or not re.fullmatch(PATTERN, p) for p in packages):
        raise ValueError("Invalid APT dependency")
    if packages:
        options = ["-o", "Acquire::Retries=3", "-o", "Acquire::http::Timeout=30"]
        subprocess.run(["apt-get", *options, "update"], check=True, timeout=300)
        subprocess.run(
            ["apt-get", *options, "install", "-y", "--no-install-recommends", *packages],
            check=True,
            timeout=900,
        )
    versions, provided_by = {}, {}
    actual, providers = package_inventory()
    for package in packages:
        name = package.split("=", 1)[0]
        if name in actual:
            versions[name] = actual[name]
        elif name in providers:
            provider, version = providers[name][0]
            versions[name] = version
            provided_by[name] = provider
        else:
            raise RuntimeError(f"APT dependency was not installed: {name}")
    Path("/opt/toolbox-toolchain.json").write_text(
        json.dumps({"apt": versions, "providers": provided_by}, indent=2)
    )


if __name__ == "__main__":
    install(sys.argv[1])
