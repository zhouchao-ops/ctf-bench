"""Assemble a clean deployment tree from versioned project files."""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED = {"data", "workspace", "deployment", "vpn", "artifacts", ".git", ".venv"}
HOST_PATH = re.compile(r"/(?:Users/[^/\s]+|home/(?!toolbox(?:/|\b))[^/\s]+)/")
ADDRESS = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])")


def assemble(destination: Path):
    if destination.exists():
        raise ValueError("目标目录已存在，请使用一个新目录")
    destination.mkdir(parents=True)
    names = (
        subprocess.check_output(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT
        )
        .decode()
        .split("\0")
    )
    for name in sorted(set(names) - {""}):
        path = Path(name)
        if path.parts[0] in EXCLUDED or name == "config/experience-review.ustc.yaml":
            continue
        if name.startswith(".env") and name != ".env.example":
            continue
        source = ROOT / path
        if not source.exists():
            continue
        if source.is_symlink() or source.suffix in {".ovpn", ".pem", ".key", ".pyc"}:
            raise ValueError(f"发布源中存在不应携带的文件：{name}")
        target = destination / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    for name in ("start.sh", "scripts/setup.sh", "scripts/start-container.sh"):
        (destination / name).chmod(0o755)
    # Empty directories are created on the target; historical files are never copied.
    validate(destination)
    return destination


def validate(directory: Path):
    files = [p for p in directory.rglob("*") if p.is_file()]
    addresses = set()
    for path in files:
        relative = path.relative_to(directory)
        if relative.parts[0] == "images":
            continue
        if path.is_symlink() or path.suffix in {".ovpn", ".pem", ".key", ".pyc"}:
            raise ValueError(f"发布包包含凭据或链接：{relative}")
        if relative.parts[0] in EXCLUDED or path.name == ".env":
            raise ValueError(f"发布包包含运行数据：{relative}")
        try:
            text = path.read_text()
        except UnicodeDecodeError:
            continue
        if HOST_PATH.search(text):
            raise ValueError(f"发布包包含宿主机绝对路径：{relative}")
        if re.search(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", text):
            raise ValueError(f"发布包包含私钥：{relative}")
        if re.search(r"\bsk-[A-Za-z0-9_-]{24,}\b", text):
            raise ValueError(f"发布包包含疑似模型密钥：{relative}")
        if relative.parts[0] != "tests":
            for value in ADDRESS.findall(text):
                if value != "0.0.0.0" and not value.startswith("127."):
                    addresses.add((str(relative), value))
    if addresses:
        raise ValueError("发布包包含固定网络地址：" + repr(sorted(addresses)))
    return {
        "checked_files": len(files),
        "host_paths": 0,
        "private_keys": 0,
        "fixed_network_addresses": 0,
        "runtime_data": 0,
    }


def checksum_manifest(directory: Path):
    entries = []
    for path in sorted(directory.rglob("*")):
        if not path.is_file() or path.name == "SHA256SUMS":
            continue
        sha = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                sha.update(chunk)
        entries.append(sha.hexdigest() + "  " + str(path.relative_to(directory)))
    (directory / "SHA256SUMS").write_text("\n".join(entries) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    directory = assemble(args.destination.resolve())
    checksum_manifest(directory)
    if args.archive:
        with tarfile.open(args.archive, "w:gz") as archive:
            archive.add(directory, arcname="qiming")
    print(json.dumps(validate(directory), ensure_ascii=False))


if __name__ == "__main__":
    main()
