"""Start a relocatable release using its bundled image or a source build."""

import argparse
import json
import os
import platform
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from .prepare_data import prepare as prepare_data
    from .setup_env import prepare, read_env
else:
    from prepare_data import prepare as prepare_data
    from setup_env import prepare, read_env

ROOT = Path(__file__).resolve().parents[1]


def public_url(value):
    parsed = urlsplit(value)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
        or any(c.isspace() for c in value)
    ):
        raise argparse.ArgumentTypeError("访问地址应为完整 HTTP(S) 地址，不能包含路径或凭据")
    return value.rstrip("/")


def run(arguments):
    subprocess.run(arguments, cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description="启明启动入口")
    parser.add_argument("--public-url", type=public_url, help="浏览器实际访问地址")
    parser.add_argument("--port", type=int, help="宿主监听端口，默认 8876")
    parser.add_argument("--bind", help="宿主监听地址，留空使用 Docker 默认监听")
    parser.add_argument("--build", action="store_true", help="联网从源码重新构建镜像")
    args = parser.parse_args()
    if args.port is not None and not 1 <= args.port <= 65535:
        parser.error("端口必须介于 1 和 65535")
    os.chdir(ROOT)
    run(["docker", "compose", "version"])
    current = read_env(ROOT / ".env")
    port = str(args.port or current.get("QIMING_PORT") or 8876)
    address = args.public_url or current.get("KALI_PUBLIC_URL") or f"http://localhost:{port}"
    public_url(address)
    updates = {"QIMING_PORT": port, "KALI_PUBLIC_URL": address}
    if args.bind is not None:
        updates["QIMING_BIND"] = args.bind
    release_file = ROOT / "release.json"
    release = json.loads(release_file.read_text()) if release_file.exists() else {}
    image_file = ROOT / "images/qiming-agent.tar"
    offline = image_file.exists() and not args.build
    if offline:
        machine = {"x86_64": "amd64", "aarch64": "arm64"}.get(
            platform.machine(), platform.machine()
        )
        if release.get("architecture") != machine:
            parser.error("镜像与目标 CPU 架构不兼容；请使用 --build 在目标服务器重新构建")
        image = release["image"]
        check = subprocess.run(
            ["docker", "image", "inspect", "-f", "{{.Id}}", image], capture_output=True, text=True
        )
        if check.returncode or check.stdout.strip() != release.get("image_id"):
            run(["docker", "image", "load", "-i", str(image_file)])
        updates["QIMING_IMAGE"] = image
    values = prepare(ROOT / ".env", updates)
    (ROOT / "workspace").mkdir(exist_ok=True)
    prepare_data(ROOT, ROOT / "data")
    if not offline:
        run(["sh", "scripts/start-container.sh", "--build-only"])
    image = values.get("QIMING_IMAGE", "qiming-agent:local")
    # Only fix ownership inside the two application mounts. Do not follow Skill links.
    ownership = (
        "import os\n"
        "for root in ('/data','/workspace'):\n"
        " for directory, dirs, files in os.walk(root, followlinks=False):\n"
        "  for path in [directory]+[os.path.join(directory,n) for n in dirs+files]:\n"
        "   os.lchown(path,1000,1000)\n"
    )
    run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--user",
            "0",
            "--cap-drop",
            "ALL",
            "--cap-add",
            "CHOWN",
            "--cap-add",
            "DAC_OVERRIDE",
            "--security-opt",
            "no-new-privileges:true",
            "-v",
            f"{ROOT / 'data'}:/data",
            "-v",
            f"{ROOT / 'workspace'}:/workspace",
            "--entrypoint",
            "python",
            image,
            "-c",
            ownership,
        ]
    )
    run(
        [
            "docker",
            "compose",
            "--env-file",
            ".env",
            "-f",
            "compose.qiming.yaml",
            "up",
            "-d",
            "--no-build",
            "--wait",
            "--wait-timeout",
            "120",
            "toolbox",
        ]
    )
    print(f"\n启明已启动：{address}\n模型配置：{address}/#settings/model", flush=True)


if __name__ == "__main__":
    main()
