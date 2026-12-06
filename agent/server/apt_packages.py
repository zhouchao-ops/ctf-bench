"""Debian package inventory shared by build-time installer and runtime checks."""

import re
import subprocess


def package_inventory():
    """Read concrete packages and Debian virtual Provides without assuming they are files."""
    result = subprocess.run(
        ["dpkg-query", "-W", "-f=${Package}\t${Version}\t${db:Status-Status}\t${Provides}\n"],
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    actual, providers = {}, {}
    for row in result.stdout.splitlines():
        parts = row.split("\t")
        if len(parts) != 4 or parts[2] != "installed":
            continue
        name, version, _, provides = parts
        actual[name] = version
        for item in provides.split(","):
            match = re.fullmatch(r"\s*([a-z0-9+.-]+)(?:\s+\(=\s*([^ )]+)\))?\s*", item)
            if match:
                providers.setdefault(match[1], []).append((name, match[2]))
    return actual, providers
