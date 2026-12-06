"""Create per-installation service tokens without bundling credentials."""

import os
import secrets
import shlex
import tempfile
from pathlib import Path


def read_env(path):
    result = {}
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip().removeprefix("export ")
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            words = shlex.split(value, comments=True)
            result[key.strip()] = words[0] if words else ""
    return result


def prepare(path, updates=None):
    values = read_env(path)
    changes = dict(updates or {})
    used = set(values.values())
    for name in ("KALI_MCP_TOKEN", "KALI_ADMIN_TOKEN", "KALI_WORKER_TOKEN"):
        if not values.get(name):
            token = secrets.token_urlsafe(32)
            while token in used:
                token = secrets.token_urlsafe(32)
            changes[name] = token
            used.add(token)
    for name, value in {
        "PORT": "8765",
        "KALI_CONCURRENCY": "4",
        "KALI_CONSOLE_NO_AUTH": "true",
    }.items():
        if name not in values:
            changes.setdefault(name, value)
    original = path.read_text().splitlines() if path.exists() else []
    lines, written = [], set()
    for line in original:
        key = line.strip().removeprefix("export ").partition("=")[0].strip()
        if key in changes:
            if key not in written:
                lines.append(key + "=" + str(changes[key]))
                written.add(key)
        else:
            lines.append(line)
    lines.extend(key + "=" + str(value) for key, value in changes.items() if key not in written)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".env-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            stream.write("\n".join(lines) + "\n")
        os.replace(temporary, path)
        path.chmod(0o600)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return read_env(path)


if __name__ == "__main__":
    prepare(Path(__file__).resolve().parents[1] / ".env")
